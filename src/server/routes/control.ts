import fs from 'fs';
import { spawn } from 'child_process';
import { Hono } from 'hono';
import { emitEvent, log } from '../../lib/logging';
import {
    finishCampaignRun,
    getControlQueueStatus,
    getLatestCampaignRun,
    getQueueStatus,
    recordControlEvent,
    recoverStaleControlJobs,
    requeueDeadControlJob,
    retryDeadMessage,
    startCampaignRun,
} from '../../lib/db';

const ROOT = process.env.METACLAW_ROOT || process.cwd();
const PY = process.env.METACLAW_PYTHON || 'python3';
const CONTROL_SCRIPT = `${ROOT}/scripts/orchestrator/autonomous_noc_control.py`;
const SUPERVISOR_SCRIPT = `${ROOT}/scripts/orchestrator/supervisor_loop.py`;
const EVENTS_PATH = `${ROOT}/docs/metrics/events.jsonl`;

type ScriptResult = { code: number; stdout: string; stderr: string };

function runScript(args: string[], env?: Record<string, string>): Promise<ScriptResult> {
    return new Promise((resolve) => {
        const child = spawn(PY, args, {
            cwd: ROOT,
            env: { ...process.env, ...(env || {}) },
            stdio: ['ignore', 'pipe', 'pipe'],
        });
        let stdout = '';
        let stderr = '';
        child.stdout.setEncoding('utf8');
        child.stderr.setEncoding('utf8');
        child.stdout.on('data', (chunk: string) => (stdout += chunk));
        child.stderr.on('data', (chunk: string) => (stderr += chunk));
        child.on('close', (code) => resolve({ code: code ?? 1, stdout: stdout.trim(), stderr: stderr.trim() }));
    });
}

function parseJsonSafe(text: string): Record<string, unknown> {
    try {
        const parsed = JSON.parse(text);
        if (parsed && typeof parsed === 'object') return parsed as Record<string, unknown>;
        return { value: parsed };
    } catch {
        return { raw: text };
    }
}

function ensureCampaignId(value: unknown): string {
    if (typeof value === 'string' && value.trim().length > 0) return value.trim();
    return `campaign_${new Date().toISOString().replace(/[-:.TZ]/g, '')}`;
}

function computeKpis(): Record<string, unknown> {
    const messageQueue = getQueueStatus();
    const controlQueue = getControlQueueStatus();
    let total = 0;
    let retries = 0;
    let blocked = 0;
    let firstPassVerify = 0;

    if (fs.existsSync(EVENTS_PATH)) {
        const lines = fs.readFileSync(EVENTS_PATH, 'utf8').split('\n').filter(Boolean);
        total = lines.length;
        for (const line of lines) {
            try {
                const row = JSON.parse(line) as Record<string, unknown>;
                if (row.event === 'supervisor_requeued' || row.event === 'review_responder_round') retries += 1;
                if (row.state_to === 'S:blocked') blocked += 1;
                if (row.event === 'dispatch_complete' && Number(row.verify_attempts || 0) === 1) firstPassVerify += 1;
            } catch {
                // Ignore malformed telemetry rows.
            }
        }
    }

    return {
        message_queue: messageQueue,
        control_queue: controlQueue,
        telemetry_events: total,
        retry_rate: total > 0 ? retries / total : 0,
        blocked_rate: total > 0 ? blocked / total : 0,
        first_pass_verify_rate: total > 0 ? firstPassVerify / total : 0,
    };
}

function emitFailureSignals(step: string, campaignId: string | null, result: ScriptResult): void {
    if (result.code === 0) return;
    const blob = `${result.stdout}\n${result.stderr}`.toLowerCase();
    if (blob.includes('verify')) {
        emitEvent('verify_gate_failed', { step, campaign_id: campaignId, error: result.stderr || result.stdout });
    }
    if (blob.includes('system:improvement') || blob.includes('auto_improvement_issue') || blob.includes('self_improvement')) {
        emitEvent('self_improvement_issued', { step, campaign_id: campaignId });
    }
}

export function createControlRoutes() {
    const app = new Hono();

    app.post('/api/control/campaign/start', async (c) => {
        const bodyRaw = await c.req.json<Record<string, unknown>>().catch(() => ({}));
        const body = (bodyRaw || {}) as Record<string, unknown>;
        const intervalSec = Number(body.interval_sec || 1800);
        const repo = String(body.repo || process.env.GITHUB_REPOSITORY || '');
        const campaignId = ensureCampaignId(body.campaign_id);

        emitEvent('control_step_start', { step: 'campaign_start', interval_sec: intervalSec, repo, campaign_id: campaignId });
        recordControlEvent(campaignId, 'control_step_start', { step: 'campaign_start', interval_sec: intervalSec, repo });

        const result = await runScript([
            CONTROL_SCRIPT,
            'start',
            '--interval-sec',
            String(Math.max(5, intervalSec)),
            ...(repo ? ['--repo', repo] : []),
        ]);

        const ok = result.code === 0;
        if (ok) {
            startCampaignRun(campaignId, { interval_sec: intervalSec, repo });
        } else {
            finishCampaignRun(campaignId, 'failed', { error: result.stderr || result.stdout });
            emitEvent('risk_gate_blocked', { step: 'campaign_start', campaign_id: campaignId, reason: 'control_start_failed' });
        }

        emitFailureSignals('campaign_start', campaignId, result);
        emitEvent('control_step_done', { step: 'campaign_start', campaign_id: campaignId, ok });
        recordControlEvent(campaignId, 'control_step_done', { step: 'campaign_start', ok });
        return c.json({ ok, campaign_id: campaignId, result: parseJsonSafe(result.stdout), stderr: result.stderr }, ok ? 200 : 500);
    });

    app.post('/api/control/campaign/stop', async (c) => {
        const bodyRaw = await c.req.json<Record<string, unknown>>().catch(() => ({}));
        const body = (bodyRaw || {}) as Record<string, unknown>;
        const latest = getLatestCampaignRun();
        const campaignId = ensureCampaignId(body.campaign_id || latest?.campaign_id || null);
        emitEvent('control_step_start', { step: 'campaign_stop', campaign_id: campaignId });
        recordControlEvent(campaignId, 'control_step_start', { step: 'campaign_stop' });

        const result = await runScript([CONTROL_SCRIPT, 'stop']);
        const ok = result.code === 0;
        if (ok) {
            finishCampaignRun(campaignId, 'stopped', { result: parseJsonSafe(result.stdout) });
        } else {
            emitEvent('risk_gate_blocked', { step: 'campaign_stop', campaign_id: campaignId, reason: 'control_stop_failed' });
        }

        emitFailureSignals('campaign_stop', campaignId, result);
        emitEvent('control_step_done', { step: 'campaign_stop', campaign_id: campaignId, ok });
        recordControlEvent(campaignId, 'control_step_done', { step: 'campaign_stop', ok });
        return c.json({ ok, campaign_id: campaignId, result: parseJsonSafe(result.stdout), stderr: result.stderr }, ok ? 200 : 500);
    });

    app.get('/api/control/campaign/status', async (c) => {
        const result = await runScript([CONTROL_SCRIPT, 'status', '--verbose']);
        const latestCampaign = getLatestCampaignRun();
        const controlQueue = getControlQueueStatus();
        return c.json(
            {
                ok: result.code === 0,
                daemon: parseJsonSafe(result.stdout),
                campaign: latestCampaign,
                control_queue: controlQueue,
                stderr: result.stderr,
            },
            result.code === 0 ? 200 : 500,
        );
    });

    app.get('/api/control/kpis', (c) => {
        return c.json({ ok: true, kpis: computeKpis() });
    });

    app.post('/api/control/recover/stalled', async (c) => {
        const bodyRaw = await c.req.json<Record<string, unknown>>().catch(() => ({}));
        const body = (bodyRaw || {}) as Record<string, unknown>;
        const thresholdMinutes = Number(body.threshold_min || 10);
        const recovered = recoverStaleControlJobs(Math.max(1, thresholdMinutes) * 60 * 1000);

        emitEvent('control_step_start', { step: 'recover_stalled', recovered_local_jobs: recovered });
        const result = await runScript([SUPERVISOR_SCRIPT, '--mode', 'sweep'], {
            SUPERVISOR_STALLED_STALE_MIN: '1',
            SUPERVISOR_MAX_STALLED_RESCUES: process.env.SUPERVISOR_MAX_STALLED_RESCUES || '3',
        });

        const supervisorMissingEnv = result.stderr.includes('Missing required env vars');
        const ok = result.code === 0 || supervisorMissingEnv;
        if (supervisorMissingEnv) {
            emitEvent('risk_gate_blocked', { step: 'recover_stalled', reason: 'missing_github_env' });
        }
        emitFailureSignals('recover_stalled', null, result);
        emitEvent('control_step_done', { step: 'recover_stalled', ok, recovered_local_jobs: recovered, degraded: supervisorMissingEnv });
        recordControlEvent(null, 'recover_stalled', {
            ok,
            degraded: supervisorMissingEnv,
            recovered_local_jobs: recovered,
            stderr: result.stderr,
        });

        return c.json(
            {
                ok,
                degraded: supervisorMissingEnv,
                recovered_local_jobs: recovered,
                stdout: result.stdout,
                stderr: result.stderr,
            },
            ok ? 200 : 500,
        );
    });

    app.post('/api/control/promote-drafts', async (c) => {
        emitEvent('control_step_start', { step: 'promote_drafts' });
        const result = await runScript([SUPERVISOR_SCRIPT, '--mode', 'sweep'], {
            SUPERVISOR_ENABLE_DRAFT_PROMOTION: 'true',
        });
        const ok = result.code === 0;
        emitFailureSignals('promote_drafts', null, result);
        emitEvent('draft_promoted', { ok });
        emitEvent('control_step_done', { step: 'promote_drafts', ok });
        recordControlEvent(null, 'promote_drafts', { ok, stderr: result.stderr });
        return c.json({ ok, stdout: result.stdout, stderr: result.stderr }, ok ? 200 : 500);
    });

    app.post('/api/control/requeue/dead/:id', (c) => {
        const id = String(c.req.param('id')).trim();
        const controlOk = requeueDeadControlJob(id);
        if (controlOk) {
            emitEvent('control_step_done', { step: 'requeue_dead', id, queue: 'control', ok: true });
            recordControlEvent(null, 'requeue_dead', { ok: true, id, queue: 'control' });
            log('INFO', `[CONTROL] Dead control job ${id} requeued`);
            return c.json({ ok: true, queue: 'control', id });
        }

        const numericId = Number(id);
        const legacyOk = Number.isFinite(numericId) ? retryDeadMessage(numericId) : false;
        if (legacyOk) {
            emitEvent('control_step_done', { step: 'requeue_dead', id: numericId, queue: 'messages', ok: true });
            recordControlEvent(null, 'requeue_dead', { ok: true, id: numericId, queue: 'messages' });
            log('INFO', `[CONTROL] Dead message ${numericId} requeued`);
            return c.json({ ok: true, queue: 'messages', id: numericId });
        }

        emitEvent('risk_gate_blocked', { step: 'requeue_dead', id, reason: 'not_found' });
        recordControlEvent(null, 'requeue_dead', { ok: false, id, reason: 'not_found' });
        return c.json({ ok: false, error: 'dead job not found' }, 404);
    });

    return app;
}
