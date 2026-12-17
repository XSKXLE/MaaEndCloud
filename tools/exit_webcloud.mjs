// Use the existing dedicated Chrome session. Never start a browser to exit it.
import { sessionEndedCheck } from './webcloud_start_page.mjs';
import { readFile } from 'node:fs/promises';
import { join } from 'node:path';

const [profile] = process.argv.slice(2);
const origin = 'https://endfield.hypergryph.com';
const delay = ms => new Promise(resolve => setTimeout(resolve, ms));
const port = Number((await readFile(join(profile, 'DevToolsActivePort'), 'utf8')).split('\n')[0]);
if (!Number.isInteger(port) || port < 1 || port > 65535) throw new Error('找不到专用浏览器连接。');
const targets = await (await fetch(`http://127.0.0.1:${port}/json/list`, { signal: AbortSignal.timeout(2500) })).json();
const pages = targets.filter(target => {
  if (target.type !== 'page') return false;
  const url = new URL(target.url);
  return url.origin === origin && url.pathname === '/cloud';
});

async function openPage(page) {
  const url = new URL(page.webSocketDebuggerUrl);
  if (url.protocol !== 'ws:' || url.hostname !== '127.0.0.1' || Number(url.port) !== port) {
    throw new Error('专用浏览器连接地址不符。');
  }
  const ws = new WebSocket(url);
  const waiting = new Map();
  let id = 0;
  try {
    await new Promise((resolve, reject) => {
      const timer = setTimeout(() => reject(new Error('专用浏览器未响应。')), 2500);
      ws.addEventListener('open', () => { clearTimeout(timer); resolve(); }, { once: true });
      ws.addEventListener('error', () => { clearTimeout(timer); reject(new Error('专用浏览器未响应。')); }, { once: true });
    });
  } catch (error) {
    ws.close();
    throw error;
  }
  ws.addEventListener('message', ({ data }) => {
    const event = JSON.parse(data);
    const pending = waiting.get(event.id);
    if (!pending) return;
    if (event.error) pending.reject(new Error('官网页面没有接受操作。'));
    else pending.resolve(event.result);
  });
  function cdp(method, params) {
    const key = ++id;
    let timer;
    return new Promise((resolve, reject) => {
      timer = setTimeout(() => reject(new Error('官网页面未响应。')), 2500);
      waiting.set(key, { resolve, reject });
      ws.send(JSON.stringify({ id: key, method, params }));
    }).finally(() => {
      // A page reload can invalidate a pending request.
      clearTimeout(timer);
      waiting.delete(key);
    });
  }
  async function inspect(label) {
    const result = await cdp('Runtime.evaluate', { returnByValue: true, expression: String.raw`(() => {
      if (location.origin !== ${JSON.stringify(origin)} || location.pathname !== '/cloud') return null;
      const buttons = [...document.querySelectorAll('button,[role=button]')];
      const hitPoint = e => {
        const r = e.getBoundingClientRect();
        const left = Math.max(0, r.left), top = Math.max(0, r.top);
        const right = Math.min(innerWidth, r.right), bottom = Math.min(innerHeight, r.bottom);
        if (right <= left || bottom <= top) return null;
        const x = (left+right)/2, y = (top+bottom)/2;
        return e.contains(document.elementFromPoint(x,y)) ? {x,y} : null;
      };
      const label = ${JSON.stringify(label ?? null)};
      const names = e => [e.getAttribute('aria-label'), e.getAttribute('title'), e.innerText].filter(Boolean).map(s => s.trim());
      const matching = label ? buttons.filter(e => names(e).includes(label) &&
        !e.matches(':disabled,[aria-disabled=true]')).map(hitPoint).filter(Boolean) : [];
      return { playing: Boolean(document.querySelector('#WelinkGameVideo')),
        ended: ${sessionEndedCheck},
        point: matching.length === 1 ? matching[0] : null };
    })()` });
    if (!result.result?.value || result.exceptionDetails) throw new Error('官网页面已切换。');
    return result.result.value;
  }
  async function releasePointerLock() {
    await cdp('Runtime.evaluate', {
      expression: `new Promise(resolve => {
        if (!document.pointerLockElement) { resolve(false); return; }
        document.exitPointerLock();
        // The floating menu slides into the viewport after unlocking.
        setTimeout(resolve, 300);
      })`,
      awaitPromise: true,
    });
  }
  async function move(point) {
    await cdp('Input.dispatchMouseEvent', { ...point, type: 'mouseMoved' });
  }
  async function click(point) {
    for (const type of ['mousePressed', 'mouseReleased']) {
      await cdp('Input.dispatchMouseEvent', { ...point, type, button: 'left', clickCount: 1 });
    }
  }
  return { ws, inspect, releasePointerLock, move, click };
}

async function waitForPoint(context, label) {
  const deadline = Date.now() + 2500;
  while (Date.now() < deadline) {
    const { point, ended } = await context.inspect(label);
    if (ended) throw new Error('官网已超时结束游戏。');
    if (point) return point;
    await delay(150);
  }
  throw new Error(`未找到官网的「${label}」按钮。`);
}

const candidates = [];
try {
  for (const page of pages) {
    const context = await openPage(page);
    candidates.push(context);
    context.state = await context.inspect();
  }
  const active = candidates.filter(({ state }) => state.playing && !state.ended);
  if (active.length > 1) throw new Error('专用浏览器中有多个游戏页面，无法确定要退出哪一个。');
  if (!active.length) {
    console.log(candidates.some(({ state }) => state.ended) ? 'already-ended' : 'not-playing');
  } else {
    const context = active[0];
    await context.releasePointerLock();
    if (!(await context.inspect('确认退出')).point) {
      if (!(await context.inspect('退出游戏')).point) {
        // Hover first: the collapsed floating menu slides sideways under the cursor.
        await context.move(await waitForPoint(context, '游戏菜单'));
        await delay(350);
        if (!(await context.inspect('退出游戏')).point) {
          await context.click(await waitForPoint(context, '游戏菜单'));
        }
      }
      await context.click(await waitForPoint(context, '退出游戏'));
    }
    await context.click(await waitForPoint(context, '确认退出'));
    const deadline = Date.now() + 12000;
    let outcome;
    while (Date.now() < deadline) {
      const state = await context.inspect('开始游戏').catch(() => null);
      if (state && (state.ended || (!state.playing && state.point))) {
        outcome = state.ended ? 'already-ended' : 'exited';
        break;
      }
      await delay(250);
    }
    if (!outcome) throw new Error('官网未返回已结束状态。');
    console.log(outcome);
  }
} catch (error) {
  console.error('WEBCLOUD_EXIT: ' + error.message);
  process.exitCode = 1;
} finally {
  for (const { ws } of candidates) ws.close();
}
