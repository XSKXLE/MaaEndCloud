// Connect to the running MXU instance; no second Maa controller or app is created.
import fs from 'node:fs/promises';
import { fileURLToPath } from 'node:url';

const [command = 'state', requestedInstance, file, controllerUuid] = process.argv.slice(2);
let instance = requestedInstance;
if (command !== 'state' && !instance) {
  const accounts = JSON.parse(await fs.readFile(new URL('../build/webcloud-accounts.json', import.meta.url), 'utf8'));
  instance = accounts.accounts[accounts.active].instance;
}
const base = 'http://127.0.0.1:12701/api';
async function request(path, body, method = body === undefined ? 'GET' : 'POST') {
  const response = await fetch(base + path, {
    method,
    headers: body === undefined ? {} : { 'Content-Type': 'application/json' },
    body: body === undefined ? undefined : JSON.stringify(body),
    signal: AbortSignal.timeout(60000),
  });
  if (!response.ok) throw new Error(`${response.status}: ${await response.text()}`);
  return response;
}
if (command === 'state') {
  console.log(JSON.stringify(await (await request('/maa/state')).json(), null, 2));
} else if (command === 'select-web-controller') {
  const chunks = [];
  for await (const chunk of process.stdin) chunks.push(chunk);
  const config = JSON.parse(Buffer.concat(chunks).toString('utf8'));
  const ws = new WebSocket(base.replace('http:', 'ws:') + '/ws');
  let timer;
  try {
    await new Promise((resolve, reject) => {
      timer = setTimeout(() => reject(new Error('Maa did not reconnect the selected web controller')), 30000);
      ws.addEventListener('message', event => {
        const data = JSON.parse(event.data);
        if (data.type === 'state-changed' && data.payload.instance_id === instance &&
            data.payload.kind === 'connected') resolve();
      });
      ws.addEventListener('error', () => reject(new Error('Maa callback connection failed')), { once: true });
      ws.addEventListener('close', () => reject(new Error('Maa callback connection closed')), { once: true });
      ws.addEventListener('open', async () => {
        try {
          await request('/config', config, 'PUT');
        } catch (error) { reject(error); }
      }, { once: true });
    });
  } finally {
    clearTimeout(timer);
    ws.close();
  }
} else if (command === 'load-resource') {
  const state = await (await request('/maa/state')).json();
  if (state.instances?.[instance]?.is_running) throw new Error('Instance is already running');
  const runtime = new URL('../build/MaaEndCloud.app/Contents/MacOS/', import.meta.url);
  const configured = file ? JSON.parse(await fs.readFile(file, 'utf8')) : {
    paths: ['resource', 'resource_macos', 'resource_cloud_macos', 'resource_cloud_web']
      .map(name => fileURLToPath(new URL(name, runtime))),
  };
  const paths = Array.isArray(configured) ? configured : configured.paths;
  if (!Array.isArray(paths) || !paths.length || paths.some(path => typeof path !== 'string' || !path)) {
    throw new Error('load-resource requires a non-empty paths array');
  }
  const ws = new WebSocket(base.replace('http:', 'ws:') + '/ws');
  let timer;
  let resIds;
  try {
    await new Promise((resolve, reject) => {
      const completed = new Map();
      let expected;
      const check = () => {
        if (!expected) return;
        const failed = expected.find(id => completed.get(id) === 'Resource.Loading.Failed');
        if (failed !== undefined) reject(new Error(`Resource loading failed: ${failed}`));
        else if (expected.every(id => completed.get(id) === 'Resource.Loading.Succeeded')) resolve();
      };
      timer = setTimeout(() => reject(new Error('Timed out waiting for resource loading callbacks')), 60000);
      ws.addEventListener('message', event => {
        let data, detail;
        try {
          data = JSON.parse(event.data);
          if (data.type !== 'maa-callback' ||
              !['Resource.Loading.Succeeded', 'Resource.Loading.Failed'].includes(data.payload.message)) return;
          detail = typeof data.payload.details === 'string' ? JSON.parse(data.payload.details) : data.payload.details;
        } catch { return; }
        if (detail?.res_id === undefined) return;
        // Loading may finish before the HTTP response returns its resource IDs.
        completed.set(String(detail.res_id), data.payload.message);
        check();
      });
      ws.addEventListener('error', () => reject(new Error('Resource callback connection failed')), { once: true });
      ws.addEventListener('close', () => reject(new Error('Resource callback connection closed before loading completed')), { once: true });
      ws.addEventListener('open', async () => {
        try {
          const result = await (await request(`/maa/instances/${instance}/resource/load`, { paths })).json();
          if (!Array.isArray(result.resIds) || !result.resIds.length) throw new Error('Resource loading returned no resource IDs');
          resIds = result.resIds;
          expected = resIds.map(String);
          check();
        } catch (error) { reject(error); }
      }, { once: true });
    });
  } finally {
    clearTimeout(timer);
    ws.close();
  }
  console.log(JSON.stringify({ ready: true, resIds }));
} else if (command === 'screenshot') {
  if (!file) throw new Error('screenshot requires an output path');
  const windows = (await (await request('/maa/state')).json()).cached_win32_windows;
  if (!controllerUuid && windows.length !== 1) throw new Error('Select one game window or supply the controller UUID');
  const uuid = controllerUuid || String(windows[0].handle);
  const subscriber_id = `codex-live-${process.pid}`;
  const ws = new WebSocket(base.replace('http:', 'ws:') + '/ws');
  await new Promise((resolve, reject) => {
    ws.addEventListener('open', resolve, { once: true });
    ws.addEventListener('error', reject, { once: true });
  });
  let timer;
  const captured = new Promise((resolve, reject) => {
    timer = setTimeout(() => reject(new Error('No fresh successful capture callback')), 15000);
    ws.addEventListener('message', event => {
      const data = JSON.parse(event.data);
      if (data.type !== 'maa-callback') return;
      let detail;
      try { detail = JSON.parse(data.payload.details); } catch { return; }
      if (String(detail.uuid) !== uuid || detail.action !== 'screencap') return;
      if (data.payload.message === 'Controller.Action.Succeeded') resolve();
      if (data.payload.message === 'Controller.Action.Failed') reject(new Error('Fresh capture failed'));
    });
  });
  try {
    await request(`/maa/instances/${instance}/screenshot/subscribe`, { subscriber_id, interval_ms: 1000 });
    await captured;
    const response = await request(`/maa/instances/${instance}/screenshot`);
    await fs.writeFile(file, Buffer.from(await response.arrayBuffer()));
  } finally {
    clearTimeout(timer);
    ws.close();
    await request(`/maa/instances/${instance}/screenshot/unsubscribe`, { subscriber_id });
  }
  console.log(file);
} else if (command === 'stop') {
  console.log(await (await request(`/maa/instances/${instance}/tasks/stop`, {})).text());
} else if (command === 'connect') {
  const state = await (await request('/maa/state')).json();
  if (state.instances?.[instance]?.is_running) throw new Error('Instance is already running');
  if (!file) throw new Error('connect requires a JSON controller configuration');
  console.log(await (await request(`/maa/instances/${instance}/connect`, JSON.parse(await fs.readFile(file, 'utf8')))).text());
} else if (command === 'enter-world') {
  const [{ interface: pi, basePath }, config] = await Promise.all(
    ['/interface', '/config'].map(async path => (await request(path)).json()));
  const selected = config.instances.find(item => item.id === instance);
  const controller = pi.controller.find(item => item.name === selected?.controllerName);
  const resource = pi.resource.find(item => item.name === selected?.resourceName) ?? pi.resource[0];
  const agents = Array.isArray(pi.agent) ? pi.agent : pi.agent ? [pi.agent] : [];
  if (!controller || !resource || !agents.length) throw new Error('Maa startup configuration is incomplete');
  const entry = 'SceneAnyEnterWorld';
  const ws = new WebSocket(base.replace('http:', 'ws:') + '/ws');
  const completed = new Map();
  let taskId;
  let timer;
  try {
    await new Promise((resolve, reject) => {
      const check = () => {
        const message = completed.get(taskId);
        if (message === 'Tasker.Task.Succeeded') resolve();
        else if (message) reject(new Error('Maa could not enter the game world'));
      };
      timer = setTimeout(() => reject(new Error('Timed out entering the game world')), 120000);
      ws.addEventListener('message', event => {
        const data = JSON.parse(event.data);
        if (data.type !== 'maa-callback') return;
        const { message, details } = data.payload;
        if (message !== 'Tasker.Task.Succeeded' && message !== 'Tasker.Task.Failed') return;
        const detail = typeof details === 'string' ? JSON.parse(details) : details;
        if (detail.entry !== entry) return;
        completed.set(detail.task_id, message);
        check();
      });
      ws.addEventListener('close', () => reject(new Error('Maa disconnected while entering the game world')), { once: true });
      ws.addEventListener('error', () => reject(new Error('Maa callback connection failed')), { once: true });
      ws.addEventListener('open', async () => {
        try {
          const state = await (await request('/maa/state')).json();
          if (Object.values(state.instances).some(item => item.is_running)) throw new Error('Maa is already running a task');
          const result = await (await request(`/maa/instances/${instance}/tasks/start`, {
            tasks: [{ entry, selected_task_id: 'webcloud-enter-world',
              pipeline_override: JSON.stringify({ [entry]: { timeout: 90000 } }) }],
            agent_configs: agents,
            cwd: basePath,
            pi_envs: { PI_VERSION: pi.version, PI_CONTROLLER: JSON.stringify(controller),
              PI_RESOURCE: JSON.stringify(resource) },
            reset_state: true,
          })).json();
          [taskId] = result.taskIds;
          if (!taskId) throw new Error('Maa did not submit an entry task');
          check();
        } catch (error) { reject(error); }
      }, { once: true });
    });
  } catch (error) {
    if (taskId && !completed.has(taskId)) await request(`/maa/instances/${instance}/tasks/stop`, {});
    throw error;
  } finally {
    clearTimeout(timer);
    ws.close();
  }
  console.log('已进入游戏大世界。');
} else if (['run', 'start', 'watch'].includes(command)) {
  const ws = new WebSocket(base.replace('http:', 'ws:') + '/ws');
  let finish;
  const done = new Promise(resolve => { finish = resolve; });
  const timer = setTimeout(() => { ws.close(); finish(); }, 60000);
  ws.addEventListener('message', event => {
    const data = JSON.parse(event.data);
    if (data.type !== 'maa-callback' && data.type !== 'state-changed') return;
    if (data.type === 'maa-callback') {
      try { data.payload.details = JSON.parse(data.payload.details); } catch {}
    }
    console.log(JSON.stringify({ time: new Date().toISOString(), ...data }));
    if (data.type === 'state-changed' && data.payload.instance_id === instance &&
        data.payload.kind === 'tasks-completed') {
      setTimeout(() => { ws.close(); finish(); }, 200);
    }
  });
  ws.addEventListener('error', event => { console.error('WebSocket connection failed'); finish(); });
  await new Promise((resolve, reject) => {
    ws.addEventListener('open', resolve, { once: true });
    ws.addEventListener('error', reject, { once: true });
  });
  if (command !== 'watch') {
    const state = await (await request('/maa/state')).json();
    if (state.instances?.[instance]?.is_running) throw new Error('Instance is already running');
    if (!file) throw new Error('run/start requires a JSON request file');
    const body = JSON.parse(await fs.readFile(file, 'utf8'));
    console.log(await (await request(`/maa/instances/${instance}/tasks/${command}`, body)).text());
  }
  await done;
  clearTimeout(timer);
} else {
  throw new Error('Use state, load-resource INSTANCE [FILE], screenshot INSTANCE FILE, connect/run/start INSTANCE FILE, enter-world INSTANCE, watch INSTANCE, or stop INSTANCE');
}
