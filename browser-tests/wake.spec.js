const { test, expect } = require('@playwright/test');
const fs = require('fs');
const html = fs.readFileSync('dashboard.html', 'utf8');
const origin = 'https://grove.e2b.app';
const base = {
  models: ['Local tools', 'Chat'], profiles: ['Default'], board: 'Test host', architecture: 'test', cores: 2,
  memory_mib: { MemTotal: 2048, MemAvailable: 1024 }, load: 0, temperature: null, training: 'No training log', requests: [],
  studio: { records: {}, versions: [], losses: [], validation: [], running: false, preview: false, resume: false },
};
const wake = (over) => ({ enabled: true, state: 'listening', reason: '', model: 'hey_grove.onnx', threshold: 0.5, triggers: 0, last: null, ...over });

// Serves the dashboard with a mocked /status and /api. `wakeState.current` is the
// wake block the next /status returns; `onWakeCall` answers a wakeWord request.
async function setup(page, wakeState, onWakeCall = () => ({})) {
  const calls = [];
  const errors = [];
  page.on('pageerror', (error) => errors.push(String(error)));
  await page.route('**/*', async (route) => {
    const request = route.request(), path = new URL(request.url()).pathname;
    if (path === '/') return route.fulfill({ contentType: 'text/html', body: html });
    const assets = { '/assets/dashboard.css': ['web/dashboard.css', 'text/css'], '/assets/dialog.css': ['web/dialog.css', 'text/css'] };
    for (const name of ['research', 'applications', 'shared', 'dashboard', 'workspace', 'editor_loader', 'coding', 'writing', 'writing_recovery', 'navigation', 'activity', 'autonomy_settings', 'chat_routing', 'user_settings', 'icm', 'bootstrap'])
      assets[`/assets/${name}.js`] = [`web/${name}.js`, 'text/javascript'];
    if (assets[path]) return route.fulfill({ contentType: assets[path][1], body: fs.readFileSync(assets[path][0], 'utf8') });
    if (path === '/status') return route.fulfill({ json: { ...base, wake: wakeState.current } });
    if (path === '/chat-routing') return route.fulfill({ json: { settings: { revision: 0, enabled: false, default: '', models: [], routes: { coding: '', research: '', writing: '' }, handoff: true, allow_remote: false }, models: [], available: false } });
    if (path !== '/api') return route.fulfill({ json: {} });
    const data = request.postDataJSON();
    calls.push(data);
    if (data.action === 'wakeWord') return route.fulfill({ json: onWakeCall(data) });
    if (data.action === 'due') return route.fulfill({ json: { due: [] } });
    return route.fulfill({ json: {} });
  });
  return { calls, errors };
}

test('listening shows the indicator, last heard text and a Turn off button', async ({ page }) => {
  const st = { current: wake({ triggers: 2, last: { text: 'what time is it' } }) };
  const { errors } = await setup(page, st);
  await page.goto(origin);
  await expect(page.locator('#wake')).toBeVisible();
  await expect(page.locator('#wake')).toHaveAttribute('data-state', 'listening');
  await expect(page.locator('#wakeText')).toContainText('Listening for the wake word (hey_grove.onnx).');
  await expect(page.locator('#wakeText')).toContainText('Last heard: “what time is it”');
  await expect(page.locator('#wakeToggle')).toHaveText('Turn off');
  expect(errors).toEqual([]);
});

test('Turn off sends wakeWord on:false and the indicator follows the reply', async ({ page }) => {
  const st = { current: wake() };
  const { calls, errors } = await setup(page, st, () => {
    st.current = wake({ state: 'paused' });
    return { wake: st.current };
  });
  await page.goto(origin);
  await expect(page.locator('#wakeToggle')).toHaveText('Turn off');
  await page.locator('#wakeToggle').click();
  await expect.poll(() => calls.some((c) => c.action === 'wakeWord' && c.on === false)).toBeTruthy();
  await expect(page.locator('#wakeText')).toHaveText('Wake word is off.');
  await expect(page.locator('#wakeToggle')).toHaveText('Turn on');
  expect(errors).toEqual([]);
});

test('Turn on resumes listening from the off state', async ({ page }) => {
  const st = { current: wake({ state: 'paused' }) };
  const { calls, errors } = await setup(page, st, () => {
    st.current = wake({ state: 'listening' });
    return { wake: st.current };
  });
  await page.goto(origin);
  await expect(page.locator('#wakeToggle')).toHaveText('Turn on');
  await page.locator('#wakeToggle').click();
  await expect.poll(() => calls.some((c) => c.action === 'wakeWord' && c.on === true)).toBeTruthy();
  expect(errors).toEqual([]);
});

test('an error state says why and offers a retry; a failed question is shown', async ({ page }) => {
  const st = { current: wake({ state: 'error', reason: 'microphone stopped', last: { error: 'model unavailable' } }) };
  const { errors } = await setup(page, st);
  await page.goto(origin);
  await expect(page.locator('#wakeText')).toContainText('Wake word stopped: microphone stopped.');
  await expect(page.locator('#wakeText')).toContainText('Turn on to retry.');
  await expect(page.locator('#wakeText')).toContainText('Last question failed: model unavailable.');
  await expect(page.locator('#wakeToggle')).toHaveText('Turn on');
  expect(errors).toEqual([]);
});

test('unavailable shows the reason and hides the off switch', async ({ page }) => {
  const st = { current: wake({ state: 'unavailable', reason: 'Zero W cannot run the wake word' }) };
  await setup(page, st);
  await page.goto(origin);
  await expect(page.locator('#wake')).toBeVisible();
  await expect(page.locator('#wakeText')).toContainText('Wake word unavailable: Zero W cannot run the wake word.');
  await expect(page.locator('#wakeToggle')).toBeHidden();
});

test('disabled keeps the whole indicator hidden', async ({ page }) => {
  const st = { current: { enabled: false, state: 'off' } };
  await setup(page, st);
  await page.goto(origin);
  await expect(page.locator('#wake')).toBeHidden();
});
