import { describe, it, expect, vi } from 'vitest';
import { diffFiredAlerts, runAlertPoll } from './alertNotifications';

// The poll/diff watermark logic (#80). Delivery is polling GET /api/alerts and
// keying "newly fired" off `last_triggered_at` advancing — NOT status, because
// repeat alerts stay `armed` after firing (backend evaluation.py:110).

const alert = (id, last_triggered_at, extra = {}) => ({
  id,
  status: 'armed',
  message: `alert ${id}`,
  last_triggered_at,
  ...extra,
});

describe('diffFiredAlerts', () => {
  it('seeds on the first poll without firing (no boot spam)', () => {
    // prev === null means "never polled". Already-triggered alerts must not
    // all notify on app boot.
    const alerts = [alert(1, '2026-07-01T10:00:00Z'), alert(2, null)];

    const { fired, watermarks } = diffFiredAlerts(null, alerts);

    expect(fired).toEqual([]);
    expect(watermarks).toEqual({ 1: '2026-07-01T10:00:00Z', 2: null });
  });

  it('fires an alert whose last_triggered_at advanced since last poll', () => {
    const prev = { 1: null };
    const alerts = [alert(1, '2026-07-01T10:00:00Z')];

    const { fired, watermarks } = diffFiredAlerts(prev, alerts);

    expect(fired.map((a) => a.id)).toEqual([1]);
    expect(watermarks[1]).toBe('2026-07-01T10:00:00Z');
  });

  it('fires a repeat alert again on a second, distinct last_triggered_at', () => {
    // Repeat alerts stay status==="armed"; only the timestamp advances.
    const prev = { 1: '2026-07-01T10:00:00Z' };
    const alerts = [
      alert(1, '2026-07-01T11:00:00Z', { repeat: true }),
    ];

    const { fired } = diffFiredAlerts(prev, alerts);

    expect(fired.map((a) => a.id)).toEqual([1]);
  });

  it('never fires the same trigger twice (unchanged timestamp)', () => {
    const prev = { 1: '2026-07-01T10:00:00Z' };
    const alerts = [alert(1, '2026-07-01T10:00:00Z')];

    const { fired } = diffFiredAlerts(prev, alerts);

    expect(fired).toEqual([]);
  });

  it('does not fire an alert that has never triggered', () => {
    const prev = { 1: null };
    const alerts = [alert(1, null)];

    const { fired } = diffFiredAlerts(prev, alerts);

    expect(fired).toEqual([]);
  });

  it('fires a newly-appeared already-triggered alert exactly once', () => {
    // Alert created + fired between polls: absent from prev, has a timestamp.
    const prev = { 1: '2026-07-01T10:00:00Z' };
    const alerts = [alert(1, '2026-07-01T10:00:00Z'), alert(2, '2026-07-01T10:05:00Z')];

    const { fired, watermarks } = diffFiredAlerts(prev, alerts);

    expect(fired.map((a) => a.id)).toEqual([2]);
    expect(watermarks[2]).toBe('2026-07-01T10:05:00Z');
  });

  it('drops watermarks for alerts that no longer exist', () => {
    const prev = { 1: '2026-07-01T10:00:00Z', 99: '2026-07-01T09:00:00Z' };
    const alerts = [alert(1, '2026-07-01T10:00:00Z')];

    const { watermarks } = diffFiredAlerts(prev, alerts);

    expect(watermarks).toEqual({ 1: '2026-07-01T10:00:00Z' });
  });
});

describe('runAlertPoll', () => {
  it('seeds on the first poll (prev null) and notifies nothing', async () => {
    const fetchAlerts = vi.fn().mockResolvedValue([alert(1, '2026-07-01T10:00:00Z')]);
    const notify = vi.fn();

    const watermarks = await runAlertPoll({ fetchAlerts, prevWatermarks: null, notify });

    expect(notify).not.toHaveBeenCalled();
    expect(watermarks).toEqual({ 1: '2026-07-01T10:00:00Z' });
  });

  it('notifies each newly-fired alert and returns the advanced watermarks', async () => {
    const fetchAlerts = vi
      .fn()
      .mockResolvedValue([alert(1, '2026-07-01T11:00:00Z'), alert(2, null)]);
    const notify = vi.fn();

    const watermarks = await runAlertPoll({
      fetchAlerts,
      prevWatermarks: { 1: '2026-07-01T10:00:00Z', 2: null },
      notify,
    });

    expect(notify).toHaveBeenCalledTimes(1);
    expect(notify.mock.calls[0][0].id).toBe(1);
    expect(watermarks[1]).toBe('2026-07-01T11:00:00Z');
  });

  it('keeps the prior watermarks when the fetch fails (no throw, no notify)', async () => {
    const fetchAlerts = vi.fn().mockRejectedValue(new Error('network'));
    const notify = vi.fn();
    const prev = { 1: '2026-07-01T10:00:00Z' };

    const watermarks = await runAlertPoll({ fetchAlerts, prevWatermarks: prev, notify });

    expect(notify).not.toHaveBeenCalled();
    expect(watermarks).toBe(prev);
  });
});
