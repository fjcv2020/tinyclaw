/**
 * SQLite-backed message queue — replaces the file-based incoming/processing/outgoing directories.
 *
 * Uses better-sqlite3 for synchronous, transactional access with WAL mode.
 * Single module-level singleton; call initQueueDb() before any other export.
 */

import Database from 'better-sqlite3';
import path from 'path';
import { EventEmitter } from 'events';
import { TINYCLAW_HOME } from './config';

// ── Types ────────────────────────────────────────────────────────────────────

export interface DbMessage {
    id: number;
    message_id: string;
    channel: string;
    sender: string;
    sender_id: string | null;
    message: string;
    agent: string | null;
    files: string | null;         // JSON array
    conversation_id: string | null;
    from_agent: string | null;
    status: 'pending' | 'processing' | 'completed' | 'dead';
    retry_count: number;
    last_error: string | null;
    created_at: number;
    updated_at: number;
    claimed_by: string | null;
}

export interface DbResponse {
    id: number;
    message_id: string;
    channel: string;
    sender: string;
    sender_id: string | null;
    message: string;
    original_message: string;
    agent: string | null;
    files: string | null;         // JSON array
    metadata: string | null;      // JSON object (plugin hook metadata)
    status: 'pending' | 'acked';
    created_at: number;
    acked_at: number | null;
}

export interface ControlJobRecord {
    id: number;
    job_id: string;
    issue_number: number;
    execution_lane: string;
    idempotency_key: string;
    policy_hash: string;
    verify_profile: string;
    status: 'planned' | 'enqueued' | 'claimed' | 'running' | 'verified' | 'reviewed' | 'merged' | 'dead';
    attempt: number;
    claimed_by_control_plane: string | null;
    failure_reason: string | null;
    created_at: number;
    updated_at: number;
}

export type ControlQueueStatus =
    | 'pending'
    | 'claimed'
    | 'running'
    | 'verified'
    | 'reviewed'
    | 'merged'
    | 'dead';

export interface QueueJobV2Record {
    id: number;
    job_id: string;
    issue_number: number;
    execution_lane: string;
    priority: number;
    status: ControlQueueStatus;
    attempt: number;
    max_attempts: number;
    idempotency_key: string;
    policy_hash: string;
    verify_profile: string;
    payload_json: string;
    claimed_by: string | null;
    claimed_at: number | null;
    available_at: number;
    last_error: string | null;
    created_at: number;
    updated_at: number;
}

export interface DeadControlJobRecord {
    id: number;
    job_id: string;
    issue_number: number;
    execution_lane: string;
    attempt: number;
    failure_reason: string;
    last_error: string | null;
    payload_json: string;
    moved_at: number;
}

export interface CampaignRunRecord {
    id: number;
    campaign_id: string;
    started_at: number;
    ended_at: number | null;
    status: string;
    summary_json: string | null;
}

export interface ControlEventRecord {
    id: number;
    campaign_id: string | null;
    event_type: string;
    event_json: string;
    created_at: number;
}

export interface EnqueueControlJobData {
    jobId: string;
    issueNumber: number;
    executionLane: 'metaos' | 'tinyclaw' | 'dual' | 'canary';
    idempotencyKey: string;
    policyHash: string;
    verifyProfile: string;
    payload: Record<string, unknown>;
    priority?: number;
    maxAttempts?: number;
    availableAt?: number;
}

export interface EnqueueMessageData {
    channel: string;
    sender: string;
    senderId?: string;
    message: string;
    messageId: string;
    agent?: string;
    files?: string[];
    conversationId?: string;
    fromAgent?: string;
}

export interface EnqueueResponseData {
    channel: string;
    sender: string;
    senderId?: string;
    message: string;
    originalMessage: string;
    messageId: string;
    agent?: string;
    files?: string[];
    metadata?: Record<string, unknown>;
}

// ── Singleton ────────────────────────────────────────────────────────────────

const QUEUE_DB_PATH = path.join(TINYCLAW_HOME, 'tinyclaw.db');
const MAX_RETRIES = 5;

let db: Database.Database | null = null;

export const queueEvents = new EventEmitter();

// ── Init ─────────────────────────────────────────────────────────────────────

export function initQueueDb(): void {
    if (db) return;

    db = new Database(QUEUE_DB_PATH);
    db.pragma('journal_mode = WAL');
    db.pragma('busy_timeout = 5000');

    db.exec(`
        CREATE TABLE IF NOT EXISTS messages (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            message_id TEXT NOT NULL UNIQUE,
            channel TEXT NOT NULL,
            sender TEXT NOT NULL,
            sender_id TEXT,
            message TEXT NOT NULL,
            agent TEXT,
            files TEXT,
            conversation_id TEXT,
            from_agent TEXT,
            status TEXT NOT NULL DEFAULT 'pending',
            retry_count INTEGER NOT NULL DEFAULT 0,
            last_error TEXT,
            created_at INTEGER NOT NULL,
            updated_at INTEGER NOT NULL,
            claimed_by TEXT
        );

        CREATE TABLE IF NOT EXISTS responses (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            message_id TEXT NOT NULL,
            channel TEXT NOT NULL,
            sender TEXT NOT NULL,
            sender_id TEXT,
            message TEXT NOT NULL,
            original_message TEXT NOT NULL,
            agent TEXT,
            files TEXT,
            metadata TEXT,
            status TEXT NOT NULL DEFAULT 'pending',
            created_at INTEGER NOT NULL,
            acked_at INTEGER
        );

        CREATE INDEX IF NOT EXISTS idx_messages_status_agent_created
            ON messages(status, agent, created_at);
        CREATE INDEX IF NOT EXISTS idx_responses_channel_status ON responses(channel, status);

        CREATE TABLE IF NOT EXISTS jobs_control (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            job_id TEXT NOT NULL UNIQUE,
            issue_number INTEGER NOT NULL,
            execution_lane TEXT NOT NULL,
            idempotency_key TEXT NOT NULL,
            policy_hash TEXT NOT NULL,
            verify_profile TEXT NOT NULL,
            status TEXT NOT NULL,
            attempt INTEGER NOT NULL DEFAULT 0,
            claimed_by_control_plane TEXT,
            failure_reason TEXT,
            created_at INTEGER NOT NULL,
            updated_at INTEGER NOT NULL
        );

        CREATE TABLE IF NOT EXISTS campaign_runs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            campaign_id TEXT NOT NULL UNIQUE,
            started_at INTEGER NOT NULL,
            ended_at INTEGER,
            status TEXT NOT NULL,
            summary_json TEXT
        );

        CREATE TABLE IF NOT EXISTS control_events (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            campaign_id TEXT,
            event_type TEXT NOT NULL,
            event_json TEXT NOT NULL,
            created_at INTEGER NOT NULL
        );

        CREATE TABLE IF NOT EXISTS jobs_queue (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            job_id TEXT NOT NULL UNIQUE,
            issue_number INTEGER NOT NULL,
            execution_lane TEXT NOT NULL,
            priority INTEGER NOT NULL DEFAULT 100,
            status TEXT NOT NULL DEFAULT 'pending',
            attempt INTEGER NOT NULL DEFAULT 0,
            max_attempts INTEGER NOT NULL DEFAULT 3,
            idempotency_key TEXT NOT NULL,
            policy_hash TEXT NOT NULL,
            verify_profile TEXT NOT NULL,
            payload_json TEXT NOT NULL,
            claimed_by TEXT,
            claimed_at INTEGER,
            available_at INTEGER NOT NULL,
            last_error TEXT,
            created_at INTEGER NOT NULL,
            updated_at INTEGER NOT NULL
        );

        CREATE TABLE IF NOT EXISTS jobs_dead_letter (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            job_id TEXT NOT NULL UNIQUE,
            issue_number INTEGER NOT NULL,
            execution_lane TEXT NOT NULL,
            attempt INTEGER NOT NULL,
            failure_reason TEXT NOT NULL,
            last_error TEXT,
            payload_json TEXT NOT NULL,
            moved_at INTEGER NOT NULL
        );

        CREATE INDEX IF NOT EXISTS idx_jobs_control_status ON jobs_control(status, updated_at);
        CREATE INDEX IF NOT EXISTS idx_campaign_runs_status ON campaign_runs(status, started_at);
        CREATE INDEX IF NOT EXISTS idx_control_events_campaign_time ON control_events(campaign_id, created_at);
        CREATE INDEX IF NOT EXISTS idx_jobs_queue_status_lane_priority
            ON jobs_queue(status, execution_lane, priority, available_at, created_at);
        CREATE INDEX IF NOT EXISTS idx_jobs_queue_claimed ON jobs_queue(status, claimed_at);
        CREATE UNIQUE INDEX IF NOT EXISTS idx_jobs_queue_idempotency ON jobs_queue(idempotency_key);
        CREATE INDEX IF NOT EXISTS idx_jobs_dead_letter_lane_time ON jobs_dead_letter(execution_lane, moved_at);
    `);

    // Drop legacy indexes/tables
    db.exec('DROP INDEX IF EXISTS idx_messages_status');
    db.exec('DROP INDEX IF EXISTS idx_messages_agent');
    db.exec('DROP TABLE IF EXISTS events');

    // Migrate: add metadata column to responses if missing
    const cols = db.prepare("PRAGMA table_info(responses)").all() as { name: string }[];
    if (!cols.some(c => c.name === 'metadata')) {
        db.exec('ALTER TABLE responses ADD COLUMN metadata TEXT');
    }
}

function getDb(): Database.Database {
    if (!db) throw new Error('Queue DB not initialized — call initQueueDb() first');
    return db;
}

// ── Messages (incoming queue) ────────────────────────────────────────────────

export function enqueueMessage(data: EnqueueMessageData): number {
    const d = getDb();
    const now = Date.now();
    const result = d.prepare(`
        INSERT INTO messages (message_id, channel, sender, sender_id, message, agent, files, conversation_id, from_agent, status, created_at, updated_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'pending', ?, ?)
    `).run(
        data.messageId,
        data.channel,
        data.sender,
        data.senderId ?? null,
        data.message,
        data.agent ?? null,
        data.files ? JSON.stringify(data.files) : null,
        data.conversationId ?? null,
        data.fromAgent ?? null,
        now,
        now,
    );
    const rowId = result.lastInsertRowid as number;
    queueEvents.emit('message:enqueued', { id: rowId, agent: data.agent });
    return rowId;
}

/**
 * Atomically claim the oldest pending message for a given agent.
 * Uses BEGIN IMMEDIATE to prevent concurrent claims.
 */
export function claimNextMessage(agentId: string): DbMessage | null {
    const d = getDb();
    const claim = d.transaction(() => {
        const row = d.prepare(`
            SELECT * FROM messages
            WHERE status = 'pending' AND (agent = ? OR (agent IS NULL AND ? = 'default'))
            ORDER BY created_at ASC
            LIMIT 1
        `).get(agentId, agentId) as DbMessage | undefined;

        if (!row) return null;

        d.prepare(`
            UPDATE messages SET status = 'processing', claimed_by = ?, updated_at = ?
            WHERE id = ?
        `).run(agentId, Date.now(), row.id);

        return { ...row, status: 'processing' as const, claimed_by: agentId };
    });

    return claim.immediate();
}

export function completeMessage(rowId: number): void {
    getDb().prepare(`
        UPDATE messages SET status = 'completed', updated_at = ? WHERE id = ?
    `).run(Date.now(), rowId);
}

export function failMessage(rowId: number, error: string): void {
    const d = getDb();
    const msg = d.prepare('SELECT retry_count FROM messages WHERE id = ?').get(rowId) as { retry_count: number } | undefined;
    if (!msg) return;

    const newCount = msg.retry_count + 1;
    const newStatus = newCount >= MAX_RETRIES ? 'dead' : 'pending';

    d.prepare(`
        UPDATE messages SET status = ?, retry_count = ?, last_error = ?, claimed_by = NULL, updated_at = ?
        WHERE id = ?
    `).run(newStatus, newCount, error, Date.now(), rowId);
}

// ── Responses (outgoing queue) ───────────────────────────────────────────────

export function enqueueResponse(data: EnqueueResponseData): number {
    const d = getDb();
    const now = Date.now();
    const result = d.prepare(`
        INSERT INTO responses (message_id, channel, sender, sender_id, message, original_message, agent, files, metadata, status, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'pending', ?)
    `).run(
        data.messageId,
        data.channel,
        data.sender,
        data.senderId ?? null,
        data.message,
        data.originalMessage,
        data.agent ?? null,
        data.files ? JSON.stringify(data.files) : null,
        data.metadata ? JSON.stringify(data.metadata) : null,
        now,
    );
    return result.lastInsertRowid as number;
}

export function getResponsesForChannel(channel: string): DbResponse[] {
    return getDb().prepare(`
        SELECT * FROM responses WHERE channel = ? AND status = 'pending' ORDER BY created_at ASC
    `).all(channel) as DbResponse[];
}

export function ackResponse(responseId: number): void {
    getDb().prepare(`
        UPDATE responses SET status = 'acked', acked_at = ? WHERE id = ?
    `).run(Date.now(), responseId);
}

export function getRecentResponses(limit: number): DbResponse[] {
    return getDb().prepare(`
        SELECT * FROM responses ORDER BY created_at DESC LIMIT ?
    `).all(limit) as DbResponse[];
}

// ── Queue status & management ────────────────────────────────────────────────

export function getQueueStatus(): {
    pending: number; processing: number; completed: number; dead: number;
    responsesPending: number;
} {
    const d = getDb();
    const counts = d.prepare(`
        SELECT status, COUNT(*) as cnt FROM messages GROUP BY status
    `).all() as { status: string; cnt: number }[];

    const result = { pending: 0, processing: 0, completed: 0, dead: 0, responsesPending: 0 };
    for (const row of counts) {
        if (row.status in result) (result as any)[row.status] = row.cnt;
    }

    const respCount = d.prepare(`
        SELECT COUNT(*) as cnt FROM responses WHERE status = 'pending'
    `).get() as { cnt: number };
    result.responsesPending = respCount.cnt;

    return result;
}

export function getDeadMessages(): DbMessage[] {
    return getDb().prepare(`
        SELECT * FROM messages WHERE status = 'dead' ORDER BY updated_at DESC
    `).all() as DbMessage[];
}

export function retryDeadMessage(rowId: number): boolean {
    const result = getDb().prepare(`
        UPDATE messages SET status = 'pending', retry_count = 0, claimed_by = NULL, updated_at = ?
        WHERE id = ? AND status = 'dead'
    `).run(Date.now(), rowId);
    return result.changes > 0;
}

export function deleteDeadMessage(rowId: number): boolean {
    const result = getDb().prepare(`
        DELETE FROM messages WHERE id = ? AND status = 'dead'
    `).run(rowId);
    return result.changes > 0;
}

/**
 * Recover messages stuck in 'processing' for longer than thresholdMs (default 10 min).
 */
export function recoverStaleMessages(thresholdMs = 10 * 60 * 1000): number {
    const cutoff = Date.now() - thresholdMs;
    const result = getDb().prepare(`
        UPDATE messages SET status = 'pending', claimed_by = NULL, updated_at = ?
        WHERE status = 'processing' AND updated_at < ?
    `).run(Date.now(), cutoff);
    return result.changes;
}

/**
 * Clean up acked responses older than the given threshold (default 24h).
 */
export function pruneAckedResponses(olderThanMs = 24 * 60 * 60 * 1000): number {
    const cutoff = Date.now() - olderThanMs;
    const result = getDb().prepare(`
        DELETE FROM responses WHERE status = 'acked' AND acked_at < ?
    `).run(cutoff);
    return result.changes;
}

/**
 * Clean up completed messages older than the given threshold (default 24h).
 * Dead messages are kept for manual review/retry.
 */
export function pruneCompletedMessages(olderThanMs = 24 * 60 * 60 * 1000): number {
    const cutoff = Date.now() - olderThanMs;
    const result = getDb().prepare(
        `DELETE FROM messages WHERE status = 'completed' AND updated_at < ?`
    ).run(cutoff);
    return result.changes;
}

/**
 * Get all distinct agent values from pending messages (for processQueue iteration).
 */
export function getPendingAgents(): string[] {
    const rows = getDb().prepare(`
        SELECT DISTINCT COALESCE(agent, 'default') as agent FROM messages WHERE status = 'pending'
    `).all() as { agent: string }[];
    return rows.map(r => r.agent);
}

// ── Lifecycle ────────────────────────────────────────────────────────────────

export function closeQueueDb(): void {
    if (db) {
        db.close();
        db = null;
    }
}

// ── Control-plane records ────────────────────────────────────────────────────

export function upsertControlJob(record: Omit<ControlJobRecord, 'id' | 'created_at' | 'updated_at'>): void {
    const now = Date.now();
    getDb().prepare(`
        INSERT INTO jobs_control
            (job_id, issue_number, execution_lane, idempotency_key, policy_hash, verify_profile, status, attempt, claimed_by_control_plane, failure_reason, created_at, updated_at)
        VALUES
            (@job_id, @issue_number, @execution_lane, @idempotency_key, @policy_hash, @verify_profile, @status, @attempt, @claimed_by_control_plane, @failure_reason, @created_at, @updated_at)
        ON CONFLICT(job_id) DO UPDATE SET
            issue_number = excluded.issue_number,
            execution_lane = excluded.execution_lane,
            idempotency_key = excluded.idempotency_key,
            policy_hash = excluded.policy_hash,
            verify_profile = excluded.verify_profile,
            status = excluded.status,
            attempt = excluded.attempt,
            claimed_by_control_plane = excluded.claimed_by_control_plane,
            failure_reason = excluded.failure_reason,
            updated_at = excluded.updated_at
    `).run({
        ...record,
        created_at: now,
        updated_at: now,
    });
}

export function listControlJobs(limit = 100): ControlJobRecord[] {
    return getDb().prepare(`
        SELECT * FROM jobs_control ORDER BY updated_at DESC LIMIT ?
    `).all(limit) as ControlJobRecord[];
}

export function enqueueControlJob(data: EnqueueControlJobData): { inserted: boolean; rowId: number | null; reason?: string } {
    const d = getDb();
    const now = Date.now();
    const priority = Math.max(1, Math.min(1000, data.priority ?? 100));
    const maxAttempts = Math.max(1, Math.min(20, data.maxAttempts ?? 3));
    const availableAt = data.availableAt ?? now;

    const existing = d.prepare(`
        SELECT id, job_id FROM jobs_queue WHERE idempotency_key = ? LIMIT 1
    `).get(data.idempotencyKey) as { id: number; job_id: string } | undefined;
    if (existing) {
        return { inserted: false, rowId: existing.id, reason: `duplicate:${existing.job_id}` };
    }

    const payloadJson = JSON.stringify(data.payload);
    const result = d.prepare(`
        INSERT INTO jobs_queue
            (job_id, issue_number, execution_lane, priority, status, attempt, max_attempts, idempotency_key, policy_hash, verify_profile, payload_json, claimed_by, claimed_at, available_at, last_error, created_at, updated_at)
        VALUES
            (?, ?, ?, ?, 'pending', 0, ?, ?, ?, ?, ?, NULL, NULL, ?, NULL, ?, ?)
    `).run(
        data.jobId,
        data.issueNumber,
        data.executionLane,
        priority,
        maxAttempts,
        data.idempotencyKey,
        data.policyHash,
        data.verifyProfile,
        payloadJson,
        availableAt,
        now,
        now,
    );

    upsertControlJob({
        job_id: data.jobId,
        issue_number: data.issueNumber,
        execution_lane: data.executionLane,
        idempotency_key: data.idempotencyKey,
        policy_hash: data.policyHash,
        verify_profile: data.verifyProfile,
        status: 'enqueued',
        attempt: 0,
        claimed_by_control_plane: null,
        failure_reason: null,
    });

    return { inserted: true, rowId: Number(result.lastInsertRowid) };
}

export function claimNextControlJob(workerId: string, lane = '', includeDual = true): QueueJobV2Record | null {
    const d = getDb();
    const claim = d.transaction(() => {
        const now = Date.now();
        const row = d.prepare(`
            SELECT * FROM jobs_queue
            WHERE
                status = 'pending'
                AND available_at <= @now
                AND (
                    @lane = ''
                    OR execution_lane = @lane
                    OR (@include_dual = 1 AND execution_lane = 'dual')
                )
            ORDER BY priority ASC, created_at ASC
            LIMIT 1
        `).get({
            now,
            lane,
            include_dual: includeDual ? 1 : 0,
        }) as QueueJobV2Record | undefined;

        if (!row) return null;

        d.prepare(`
            UPDATE jobs_queue
            SET status = 'claimed', claimed_by = ?, claimed_at = ?, updated_at = ?
            WHERE id = ?
        `).run(workerId, now, now, row.id);

        upsertControlJob({
            job_id: row.job_id,
            issue_number: row.issue_number,
            execution_lane: row.execution_lane,
            idempotency_key: row.idempotency_key,
            policy_hash: row.policy_hash,
            verify_profile: row.verify_profile,
            status: 'claimed',
            attempt: row.attempt,
            claimed_by_control_plane: workerId,
            failure_reason: null,
        });

        return {
            ...row,
            status: 'claimed' as const,
            claimed_by: workerId,
            claimed_at: now,
            updated_at: now,
        };
    });

    return claim.immediate();
}

export function markControlJobRunning(jobId: string, workerId: string | null = null): boolean {
    const d = getDb();
    const row = d.prepare(`SELECT * FROM jobs_queue WHERE job_id = ? LIMIT 1`).get(jobId) as QueueJobV2Record | undefined;
    if (!row) return false;
    const now = Date.now();

    d.prepare(`
        UPDATE jobs_queue
        SET status = 'running', claimed_by = COALESCE(?, claimed_by), claimed_at = COALESCE(claimed_at, ?), updated_at = ?
        WHERE job_id = ?
    `).run(workerId, now, now, jobId);

    upsertControlJob({
        job_id: row.job_id,
        issue_number: row.issue_number,
        execution_lane: row.execution_lane,
        idempotency_key: row.idempotency_key,
        policy_hash: row.policy_hash,
        verify_profile: row.verify_profile,
        status: 'running',
        attempt: row.attempt,
        claimed_by_control_plane: workerId ?? row.claimed_by,
        failure_reason: null,
    });
    return true;
}

export function advanceControlJobStatus(jobId: string, status: Extract<ControlQueueStatus, 'verified' | 'reviewed' | 'merged'>): boolean {
    const d = getDb();
    const row = d.prepare(`SELECT * FROM jobs_queue WHERE job_id = ? LIMIT 1`).get(jobId) as QueueJobV2Record | undefined;
    if (!row) return false;
    const now = Date.now();
    d.prepare(`
        UPDATE jobs_queue
        SET status = ?, updated_at = ?
        WHERE job_id = ?
    `).run(status, now, jobId);

    upsertControlJob({
        job_id: row.job_id,
        issue_number: row.issue_number,
        execution_lane: row.execution_lane,
        idempotency_key: row.idempotency_key,
        policy_hash: row.policy_hash,
        verify_profile: row.verify_profile,
        status,
        attempt: row.attempt,
        claimed_by_control_plane: row.claimed_by,
        failure_reason: null,
    });
    return true;
}

export function failControlJob(jobId: string, failureReason: string, lastError: string, retryDelayMs = 60_000): { status: 'pending' | 'dead' | 'not_found'; attempt: number } {
    const d = getDb();
    const tx = d.transaction(() => {
        const row = d.prepare(`SELECT * FROM jobs_queue WHERE job_id = ? LIMIT 1`).get(jobId) as QueueJobV2Record | undefined;
        if (!row) return { status: 'not_found' as const, attempt: 0 };

        const now = Date.now();
        const nextAttempt = row.attempt + 1;
        if (nextAttempt >= row.max_attempts) {
            d.prepare(`
                UPDATE jobs_queue
                SET status = 'dead', attempt = ?, last_error = ?, claimed_by = NULL, claimed_at = NULL, updated_at = ?
                WHERE job_id = ?
            `).run(nextAttempt, lastError, now, jobId);

            d.prepare(`
                INSERT INTO jobs_dead_letter
                    (job_id, issue_number, execution_lane, attempt, failure_reason, last_error, payload_json, moved_at)
                VALUES
                    (?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(job_id) DO UPDATE SET
                    attempt = excluded.attempt,
                    failure_reason = excluded.failure_reason,
                    last_error = excluded.last_error,
                    payload_json = excluded.payload_json,
                    moved_at = excluded.moved_at
            `).run(
                row.job_id,
                row.issue_number,
                row.execution_lane,
                nextAttempt,
                failureReason,
                lastError,
                row.payload_json,
                now,
            );

            upsertControlJob({
                job_id: row.job_id,
                issue_number: row.issue_number,
                execution_lane: row.execution_lane,
                idempotency_key: row.idempotency_key,
                policy_hash: row.policy_hash,
                verify_profile: row.verify_profile,
                status: 'dead',
                attempt: nextAttempt,
                claimed_by_control_plane: null,
                failure_reason: failureReason,
            });
            return { status: 'dead' as const, attempt: nextAttempt };
        }

        const availableAt = now + Math.max(1_000, retryDelayMs);
        d.prepare(`
            UPDATE jobs_queue
            SET status = 'pending', attempt = ?, last_error = ?, claimed_by = NULL, claimed_at = NULL, available_at = ?, updated_at = ?
            WHERE job_id = ?
        `).run(nextAttempt, lastError, availableAt, now, jobId);

        upsertControlJob({
            job_id: row.job_id,
            issue_number: row.issue_number,
            execution_lane: row.execution_lane,
            idempotency_key: row.idempotency_key,
            policy_hash: row.policy_hash,
            verify_profile: row.verify_profile,
            status: 'enqueued',
            attempt: nextAttempt,
            claimed_by_control_plane: null,
            failure_reason: failureReason,
        });
        return { status: 'pending' as const, attempt: nextAttempt };
    });

    return tx.immediate();
}

export function recoverStaleControlJobs(thresholdMs = 10 * 60 * 1000): number {
    const d = getDb();
    const cutoff = Date.now() - thresholdMs;
    const stale = d.prepare(`
        SELECT * FROM jobs_queue
        WHERE status IN ('claimed', 'running') AND claimed_at IS NOT NULL AND claimed_at < ?
    `).all(cutoff) as QueueJobV2Record[];
    if (stale.length === 0) return 0;

    const now = Date.now();
    const tx = d.transaction(() => {
        d.prepare(`
            UPDATE jobs_queue
            SET status = 'pending', claimed_by = NULL, claimed_at = NULL, available_at = ?, last_error = ?, updated_at = ?
            WHERE status IN ('claimed', 'running') AND claimed_at IS NOT NULL AND claimed_at < ?
        `).run(now, 'stale_recovered', now, cutoff);

        for (const row of stale) {
            upsertControlJob({
                job_id: row.job_id,
                issue_number: row.issue_number,
                execution_lane: row.execution_lane,
                idempotency_key: row.idempotency_key,
                policy_hash: row.policy_hash,
                verify_profile: row.verify_profile,
                status: 'enqueued',
                attempt: row.attempt,
                claimed_by_control_plane: null,
                failure_reason: 'stale_recovered',
            });
        }
    });
    tx.immediate();
    return stale.length;
}

export function getDeadControlJobs(limit = 100): DeadControlJobRecord[] {
    return getDb().prepare(`
        SELECT * FROM jobs_dead_letter ORDER BY moved_at DESC LIMIT ?
    `).all(limit) as DeadControlJobRecord[];
}

export function requeueDeadControlJob(jobId: string): boolean {
    const d = getDb();
    const dead = d.prepare(`SELECT * FROM jobs_dead_letter WHERE job_id = ? LIMIT 1`).get(jobId) as DeadControlJobRecord | undefined;
    if (!dead) return false;

    const row = d.prepare(`SELECT * FROM jobs_queue WHERE job_id = ? LIMIT 1`).get(jobId) as QueueJobV2Record | undefined;
    if (!row) return false;

    const now = Date.now();
    const result = d.prepare(`
        UPDATE jobs_queue
        SET status = 'pending', attempt = 0, claimed_by = NULL, claimed_at = NULL, available_at = ?, last_error = NULL, updated_at = ?
        WHERE job_id = ? AND status = 'dead'
    `).run(now, now, jobId);
    if (result.changes === 0) return false;

    d.prepare(`DELETE FROM jobs_dead_letter WHERE job_id = ?`).run(jobId);
    upsertControlJob({
        job_id: row.job_id,
        issue_number: row.issue_number,
        execution_lane: row.execution_lane,
        idempotency_key: row.idempotency_key,
        policy_hash: row.policy_hash,
        verify_profile: row.verify_profile,
        status: 'enqueued',
        attempt: 0,
        claimed_by_control_plane: null,
        failure_reason: null,
    });
    return true;
}

export function getControlQueueStatus(): {
    total: number;
    byStatus: Record<string, number>;
    byLane: Record<string, Record<string, number>>;
    deadLetter: number;
} {
    const d = getDb();
    const rows = d.prepare(`
        SELECT execution_lane, status, COUNT(*) as cnt
        FROM jobs_queue
        GROUP BY execution_lane, status
    `).all() as { execution_lane: string; status: string; cnt: number }[];

    const byStatus: Record<string, number> = {};
    const byLane: Record<string, Record<string, number>> = {};
    let total = 0;
    for (const row of rows) {
        total += row.cnt;
        byStatus[row.status] = (byStatus[row.status] || 0) + row.cnt;
        byLane[row.execution_lane] = byLane[row.execution_lane] || {};
        byLane[row.execution_lane][row.status] = (byLane[row.execution_lane][row.status] || 0) + row.cnt;
    }
    const deadLetterRow = d.prepare(`SELECT COUNT(*) as cnt FROM jobs_dead_letter`).get() as { cnt: number };

    return {
        total,
        byStatus,
        byLane,
        deadLetter: deadLetterRow.cnt,
    };
}

export function startCampaignRun(campaignId: string, summary: Record<string, unknown> | null = null): void {
    const now = Date.now();
    getDb().prepare(`
        INSERT INTO campaign_runs (campaign_id, started_at, ended_at, status, summary_json)
        VALUES (?, ?, NULL, 'running', ?)
        ON CONFLICT(campaign_id) DO UPDATE SET
            status = 'running',
            ended_at = NULL,
            summary_json = excluded.summary_json
    `).run(campaignId, now, summary ? JSON.stringify(summary) : null);
}

export function finishCampaignRun(campaignId: string, status: 'stopped' | 'failed' | 'completed', summary: Record<string, unknown> | null = null): void {
    getDb().prepare(`
        UPDATE campaign_runs
        SET status = ?, ended_at = ?, summary_json = ?
        WHERE campaign_id = ?
    `).run(status, Date.now(), summary ? JSON.stringify(summary) : null, campaignId);
}

export function getLatestCampaignRun(): CampaignRunRecord | null {
    const row = getDb().prepare(`
        SELECT * FROM campaign_runs ORDER BY started_at DESC LIMIT 1
    `).get() as CampaignRunRecord | undefined;
    return row || null;
}

export function recordControlEvent(campaignId: string | null, eventType: string, eventPayload: Record<string, unknown>): number {
    const result = getDb().prepare(`
        INSERT INTO control_events (campaign_id, event_type, event_json, created_at)
        VALUES (?, ?, ?, ?)
    `).run(campaignId, eventType, JSON.stringify(eventPayload), Date.now());
    return Number(result.lastInsertRowid);
}

export function listControlEvents(limit = 200, campaignId: string | null = null): ControlEventRecord[] {
    if (campaignId) {
        return getDb().prepare(`
            SELECT * FROM control_events WHERE campaign_id = ? ORDER BY created_at DESC LIMIT ?
        `).all(campaignId, limit) as ControlEventRecord[];
    }
    return getDb().prepare(`
        SELECT * FROM control_events ORDER BY created_at DESC LIMIT ?
    `).all(limit) as ControlEventRecord[];
}
