import http from 'node:http';
import { findStartControl, sessionEndedCheck } from './webcloud_start_page.mjs';
import { readFileSync } from 'node:fs';
import { execFileSync } from 'node:child_process';
import { fileURLToPath } from 'node:url';

const cli = fileURLToPath(new URL('../dependencies/agent-browser/agent-browser', import.meta.url));
const browserSession = process.env.MAA_WEBCLOUD_SESSION || 'maa-webcloud';
const connection = JSON.parse(execFileSync(cli, ['--session', browserSession, '--json', 'get', 'cdp-url'], { encoding: 'utf8' }));
if (!connection.success) throw new Error('Maa browser session is unavailable');
const ws = new WebSocket(connection.data.cdpUrl);
await new Promise((resolve, reject) => {
  ws.addEventListener('open', resolve, { once: true });
  ws.addEventListener('error', reject, { once: true });
});

let nextId = 0;
let server;
let requestDeadline = Infinity;
let sessionId;
let targetId;
let windowId;
let coordinateScale = { x: 1, y: 1 };
const heldKeys = new Set();
let buttons = 0;
let pointer = { x: 640, y: 360 };

class SessionEndedError extends Error {
  constructor() {
    super('官网提示本次游戏已自动结束');
  }
}

const pending = new Map();
ws.addEventListener('message', event => {
  const value = JSON.parse(event.data);
  if ((value.method === 'Target.detachedFromTarget' && value.params.sessionId === sessionId) ||
      (value.method === 'Target.targetDestroyed' && value.params.targetId === targetId)) {
    invalidateBinding(sessionId);
  }
  const request = pending.get(value.id);
  if (!request) return;
  pending.delete(value.id);
  clearTimeout(request.timer);
  if (value.error) request.reject(new Error(value.error.message));
  else request.resolve(value.result);
});
ws.addEventListener('close', () => {
  for (const request of pending.values()) {
    clearTimeout(request.timer);
    request.reject(new Error('Maa browser connection closed'));
  }
  pending.clear();
  server?.close();
});

function cdp(method, params = {}, sessionId) {
  if (ws.readyState !== WebSocket.OPEN) return Promise.reject(new Error('Maa browser connection closed'));
  const timeout = Math.min(4000, requestDeadline - Date.now());
  if (timeout <= 0) return Promise.reject(new Error('Maa browser request timed out'));
  return new Promise((resolve, reject) => {
    const id = ++nextId;
    const timer = setTimeout(() => {
      pending.delete(id);
      reject(new Error(`Browser command timed out: ${method}`));
    }, timeout);
    pending.set(id, { resolve, reject, timer });
    ws.send(JSON.stringify({ id, method, params, ...(sessionId ? { sessionId } : {}) }));
  });
}

function invalidateBinding(expectedSession) {
  if (sessionId !== expectedSession) return;
  sessionId = undefined;
  targetId = undefined;
  windowId = undefined;
  coordinateScale = { x: 1, y: 1 };
  heldKeys.clear();
  buttons = 0;
  pointer = { x: 640, y: 360 };
}

async function page(method, params) {
  const currentSession = sessionId;
  if (!currentSession) throw new Error('Maa game page disconnected; reconnect on the next request');
  try {
    return await cdp(method, params, currentSession);
  } catch (error) {
    if (/Session with given id not found|No session with given id/i.test(error.message)) {
      invalidateBinding(currentSession);
    }
    // An input may already have reached the game. Never retry it after reconnecting.
    throw error;
  }
}

async function setBackgroundViewport() {
  await page('Emulation.setDeviceMetricsOverride', { width: 1280, height: 720, deviceScaleFactor: 1, mobile: false });
}

async function ensureBinding() {
  if (sessionId) return;
  const { targetInfos } = await cdp('Target.getTargets');
  const targets = targetInfos.filter(target => target.type === 'page' &&
    target.url.startsWith('https://endfield.hypergryph.com/cloud'));
  let selected = targets[0];
  if (targets.length > 1) {
    const games = [];
    for (const target of targets) {
      const attached = await cdp('Target.attachToTarget', { targetId: target.targetId, flatten: true });
      try {
        const result = await cdp('Runtime.evaluate', {
          expression: 'Boolean(document.querySelector("#WelinkGameVideo"))', returnByValue: true,
        }, attached.sessionId);
        if (result.exceptionDetails) throw new Error('Cannot inspect official cloud-game page');
        if (result.result.value === true) games.push(target);
      } finally {
        await cdp('Target.detachFromTarget', { sessionId: attached.sessionId });
      }
    }
    if (games.length !== 1) throw new Error('Exactly one active cloud-game page is required in the Maa browser');
    [selected] = games;
  }
  if (!selected) throw new Error('Open the official cloud-game page in the Maa browser');
  const attached = await cdp('Target.attachToTarget', { targetId: selected.targetId, flatten: true });
  sessionId = attached.sessionId;
  targetId = selected.targetId;
  try {
    await page('Page.enable');
    if (headless) {
      const source = readFileSync(new URL('./webcloud_background_pointer.js', import.meta.url), 'utf8');
      await page('Page.addScriptToEvaluateOnNewDocument', { source });
      const installed = await page('Runtime.evaluate', { expression: source });
      if (installed.exceptionDetails) throw new Error('Cannot isolate the background game pointer');
      await setBackgroundViewport();
    } else {
      await page('Emulation.clearDeviceMetricsOverride');
      const bounds = await cdp('Browser.getWindowForTarget', { targetId });
      windowId = bounds.windowId;
    }
    if (sessionId !== attached.sessionId) throw new Error('Maa game page disconnected during reconnect');
  } catch (error) {
    invalidateBinding(attached.sessionId);
    throw error;
  }
}

const headless = (await cdp('Browser.getVersion')).userAgent.includes('HeadlessChrome/');
await cdp('Target.setDiscoverTargets', { discover: true });
await ensureBinding();

async function startGame({ allow_start, allow_queue_reset, allow_session_reset, allow_page_reload }) {
  const options = { allow_start: allow_start === true, allow_queue_reset: allow_queue_reset === true,
    allow_session_reset: allow_session_reset === true, allow_page_reload: allow_page_reload === true };
  const result = await page('Runtime.evaluate', {
    expression: `(${findStartControl})(${JSON.stringify(options)}, ${sessionEndedCheck})`, returnByValue: true,
  });
  const value = result.result.value;
  if (!value) throw new Error('Cannot inspect the cloud-game start button');
  if (!value.point) return value.status;
  for (const type of ['mousePressed', 'mouseReleased']) {
    await page('Input.dispatchMouseEvent', { type, ...value.point, button: 'left', clickCount: 1 });
  }
  return value.status;
}

async function readCommand(request) {
  if (request.headers.origin) throw new Error('Browser-origin requests are not accepted');
  let body = '';
  for await (const chunk of request) {
    body += chunk;
    if (body.length > 65536) throw new Error('Command body too large');
  }
  return JSON.parse(body);
}

const keyMap = new Map();
const letters = { 0:'A',1:'S',2:'D',3:'F',4:'H',5:'G',6:'Z',7:'X',8:'C',9:'V',11:'B',12:'Q',13:'W',14:'E',15:'R',16:'Y',17:'T',31:'O',32:'U',34:'I',35:'P',37:'L',38:'J',40:'K',45:'N',46:'M' };
for (const [hardware, letter] of Object.entries(letters)) keyMap.set(Number(hardware), { key: letter.toLowerCase(), code: `Key${letter}`, windowsVirtualKeyCode: letter.charCodeAt(0) });
const digits = { 18:'1',19:'2',20:'3',21:'4',22:'6',23:'5',25:'9',26:'7',28:'8',29:'0' };
for (const [hardware, digit] of Object.entries(digits)) keyMap.set(Number(hardware), { key: digit, code: `Digit${digit}`, windowsVirtualKeyCode: digit.charCodeAt(0) });
const specials = [
  [36,'Enter','Enter',13],[48,'Tab','Tab',9],[49,' ','Space',32],[51,'Backspace','Backspace',8],
  [53,'Escape','Escape',27],[55,'Meta','MetaLeft',91],[54,'Meta','MetaRight',92],
  [56,'Shift','ShiftLeft',16],[60,'Shift','ShiftRight',16],[58,'Alt','AltLeft',18],
  [61,'Alt','AltRight',18],[59,'Control','ControlLeft',17],[62,'Control','ControlRight',17],
  [123,'ArrowLeft','ArrowLeft',37],[124,'ArrowRight','ArrowRight',39],[125,'ArrowDown','ArrowDown',40],[126,'ArrowUp','ArrowUp',38],
  [117,'Delete','Delete',46],[115,'Home','Home',36],[119,'End','End',35],[116,'PageUp','PageUp',33],[121,'PageDown','PageDown',34],
];
for (const [hardware,key,code,windowsVirtualKeyCode] of specials) keyMap.set(hardware,{key,code,windowsVirtualKeyCode});
[122,120,99,118,96,97,98,100,101,109,103,111].forEach((hardware,index)=>keyMap.set(hardware,{key:`F${index+1}`,code:`F${index+1}`,windowsVirtualKeyCode:112+index}));

const contacts = ['left','right','middle'];
const masks = [1,2,4];
function modifiers() {
  return (heldKeys.has(58)||heldKeys.has(61)?1:0) | (heldKeys.has(59)||heldKeys.has(62)?2:0) |
    (heldKeys.has(55)||heldKeys.has(54)?4:0) | (heldKeys.has(56)||heldKeys.has(60)?8:0);
}

async function rendererState(waitForFrame = false) {
  const result = await page('Runtime.evaluate', { expression: `new Promise(resolve => {
    const media=document.querySelector('#WelinkGameVideo');
    const sample=()=>{
      if (${sessionEndedCheck}) { resolve({ sessionEnded: true }); return; }
      if(!media){resolve(null);return;}
      const r=media.getBoundingClientRect();
      resolve({width:media.videoWidth||media.width,height:media.videoHeight||media.height,
        x:r.x,y:r.y,displayWidth:r.width,displayHeight:r.height,
        innerWidth,innerHeight,outerWidth,outerHeight,devicePixelRatio,
        isVideo:media.tagName==='VIDEO',readyState:media.readyState,
        frames:media.getVideoPlaybackQuality?.().totalVideoFrames??null});
    };
    if(!${waitForFrame}){sample();return;}
    let frame,timer;
    const finish=()=>{
      cancelAnimationFrame(frame);clearTimeout(timer);
      media?.removeEventListener('resize',finish);sample();
    };
    media?.addEventListener('resize',finish,{once:true});
    frame=requestAnimationFrame(()=>{frame=requestAnimationFrame(finish);});
    timer=setTimeout(finish,80);
  })`, awaitPromise:true, returnByValue:true });
  if (result.result.value?.sessionEnded) throw new SessionEndedError();
  return result.result.value;
}

function viewportReady(value) {
  if (headless) return Math.abs(value.innerWidth * value.devicePixelRatio - 1280) < 1 &&
    Math.abs(value.innerHeight * value.devicePixelRatio - 720) < 1;
  return value.innerWidth === 1280 && value.innerHeight === 720;
}

function rendererReady(value) {
  // Chromium rounds layout at fractional page zoom; tolerate subpixel noise only.
  const aligned = (actual, expected) => Math.abs(actual - expected) <= 1 / 32;
  return value && viewportReady(value) && value.width >= 1280 && value.height >= 720 &&
    Math.abs(value.width/value.height-16/9) <= 0.002 && aligned(value.x, 0) && aligned(value.y, 0) &&
    aligned(value.displayWidth, value.innerWidth) && aligned(value.displayHeight, value.innerHeight) &&
    (!value.isVideo || value.readyState >= 2);
}

function rememberScale(width, height) {
  coordinateScale = { x: width / 1280, y: height / 720 };
}

function pagePoint(point) {
  return { x: point.x * coordinateScale.x, y: point.y * coordinateScale.y };
}

async function geometry() {
  let value = await rendererState();
  if (!value) throw new Error('Enter the game in the dedicated Maa Chrome window');
  if (rendererReady(value)) {
    rememberScale(value.innerWidth, value.innerHeight);
    return;
  }

  const deadline = Math.min(Date.now()+3200, requestDeadline-500);
  const initialFrames = value.frames;
  if (headless && !viewportReady(value)) {
    // Drop the cached override first: Chromium can ignore an identical request after another client resized the page.
    console.log(`Restoring background viewport: ${value.innerWidth}x${value.innerHeight} at ${value.devicePixelRatio}`);
    await page('Emulation.clearDeviceMetricsOverride');
    await setBackgroundViewport();
  }
  let lastBounds;
  while (Date.now() < deadline) {
    if (!headless && !viewportReady(value)) {
      const { bounds } = await cdp('Browser.getWindowBounds', { windowId });
      if (bounds.windowState !== 'normal') {
        await cdp('Browser.setWindowBounds', { windowId, bounds: { windowState:'normal' } });
        lastBounds = undefined;
      } else if (Math.abs(bounds.width-value.outerWidth) <= 2 && Math.abs(bounds.height-value.outerHeight) <= 2) {
        // Window bounds use native points; innerWidth/Height include page zoom.
        const zoom = value.outerWidth / value.innerWidth;
        if (!Number.isFinite(zoom) || zoom <= 0 || !value.innerHeight) throw new Error('Game viewport dimensions are unavailable');
        const width = Math.round(bounds.width+(1280-value.innerWidth)*zoom);
        const height = Math.round(bounds.height+(720-value.innerHeight)*zoom);
        const target = `${width}x${height}`;
        if (lastBounds !== target && (bounds.width !== width || bounds.height !== height)) {
          await cdp('Browser.setWindowBounds', { windowId, bounds: { width,height } });
          lastBounds = target;
        }
      }
    }
    value = await rendererState(true);
    if (!value) throw new Error('Game renderer disappeared during window calibration');
    const freshFrame = !value.isVideo || initialFrames === null || value.frames !== initialFrames;
    if (rendererReady(value) && freshFrame) {
      rememberScale(value.innerWidth, value.innerHeight);
      return;
    }
  }
  throw new Error('Waiting for the game to restore 1280x720 and a fresh 16:9 video frame; reconnect in Maa after the stream recovers');
}

async function releasePointerLock() {
  const result = await page('Runtime.evaluate', { expression: `new Promise(resolve=>{
    if(!document.pointerLockElement){resolve(false);return;}
    document.addEventListener('pointerlockchange',()=>resolve(true),{once:true});
    document.exitPointerLock();
    setTimeout(()=>resolve(true),300);
  })`, awaitPromise:true, returnByValue:true });
  if (result.result.value) console.log('Released browser pointer lock before absolute game input');
}

async function waitForPointerFrame() {
  await page('Runtime.evaluate', {
    expression: 'new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(() => resolve(true))))',
    awaitPromise: true,
  });
}

async function recenterPointerForLook(resetX, resetY) {
  const from = { ...pointer };
  // Reset only the exhausted axis: a horizontal turn must not add pitch.
  const center = { x: resetX ? 640 : pointer.x, y: resetY ? 360 : pointer.y };
  const pressAlt = !heldKeys.has(58) && !heldKeys.has(61);
  try {
    if (pressAlt) await action({ type: 'keyDown', key: 58 });
    await waitForPointerFrame();
    await releasePointerLock();
    await action({ type: 'mouseMove', contact: 0, ...center });
    await waitForPointerFrame();
  } finally {
    if (pressAlt && heldKeys.has(58)) await action({ type: 'keyUp', key: 58 });
  }
  console.log('Recentered pointer for relative movement', JSON.stringify({ from, to: pointer }));
}

async function positionPointer(next, contact) {
  const pressAlt = !heldKeys.has(58) && !heldKeys.has(61) && !buttons;
  try {
    // Absolute hover and sprint anchors position the cursor, not the camera.
    if (pressAlt) {
      await action({ type: 'keyDown', key: 58 });
      await waitForPointerFrame();
    }
    if (pressAlt || heldKeys.has(58) || heldKeys.has(61)) await releasePointerLock();
    pointer = next;
    await page('Input.dispatchMouseEvent', { type: 'mouseMoved', ...pagePoint(pointer),
      button: buttons ? contacts[contact] : 'none', buttons, modifiers: modifiers() });
    if (pressAlt) await waitForPointerFrame();
  } finally {
    if (pressAlt && heldKeys.has(58)) await action({ type: 'keyUp', key: 58 });
  }
}

async function action(value) {
  switch (value.type) {
    case 'mouseDown':
    case 'mouseMove':
    case 'mouseUp': {
      if (!Number.isInteger(value.contact) || !contacts[value.contact]) throw new Error('Unsupported mouse contact');
      if (!Number.isFinite(value.x)||!Number.isFinite(value.y)||value.x<0||value.x>=1280||value.y<0||value.y>=720) throw new Error('Mouse point is outside the game');
      const next = { x: value.x, y: value.y };
      if (value.type !== 'mouseUp' && (pointer.x !== next.x || pointer.y !== next.y)) {
        await positionPointer(next, value.contact);
      }
      pointer = next;
      if (value.type === 'mouseMove') break;
      if (value.type === 'mouseDown') {
        await releasePointerLock();
        buttons |= masks[value.contact];
      } else buttons &= ~masks[value.contact];
      await page('Input.dispatchMouseEvent', {type:({mouseDown:'mousePressed',mouseMove:'mouseMoved',mouseUp:'mouseReleased'})[value.type], ...pagePoint(pointer),
        button: value.type==='mouseMove'&&!buttons?'none':contacts[value.contact], buttons, clickCount: value.type==='mouseMove'?0:1, modifiers:modifiers() });
      break;
    }
    case 'keyDown':
    case 'keyUp': {
      const key = keyMap.get(value.key);
      if (!key) throw new Error(`Unsupported macOS key: ${value.key}`);
      if (value.type === 'keyDown') {
        if (value.key === 53) await releasePointerLock();
        const { root } = await page('DOM.getDocument');
        const { nodeId } = await page('DOM.querySelector', { nodeId: root.nodeId, selector: '#WelinkGameVideo' });
        if (!nodeId) throw new Error('Game canvas is unavailable');
        await page('DOM.focus', { nodeId });
      }
      if (value.type==='keyDown') heldKeys.add(value.key); else heldKeys.delete(value.key);
      await page('Input.dispatchKeyEvent',{type:value.type==='keyDown'?'rawKeyDown':'keyUp',...key,modifiers:modifiers()});
      break;
    }
    case 'inputText':
      if (typeof value.text !== 'string') throw new Error('Text is required');
      await page('Input.insertText',{text:value.text});
      break;
    case 'scroll':
      if (![value.dx,value.dy].every(Number.isFinite)) throw new Error('Scroll deltas are required');
      await page('Input.dispatchMouseEvent',{type:'mouseWheel',...pagePoint(pointer),deltaX:value.dx,deltaY:value.dy,modifiers:modifiers()});
      break;
    case 'relativeMove': {
      if (![value.dx,value.dy].every(Number.isFinite)) throw new Error('Movement deltas are required');
      let dx = value.dx, dy = value.dy;
      while (dx !== 0 || dy !== 0) {
        const resetX = pointer.x + dx < 0 || pointer.x + dx > 1279;
        const resetY = pointer.y + dy < 0 || pointer.y + dy > 719;
        if (resetX || resetY) {
          await recenterPointerForLook(resetX, resetY);
        }
        const target = { x: pointer.x + dx, y: pointer.y + dy };
        const next = { x: Math.max(0, Math.min(1279, target.x)), y: Math.max(0, Math.min(719, target.y)) };
        dx = target.x - next.x;
        dy = target.y - next.y;
        pointer = next;
        await page('Input.dispatchMouseEvent',{type:'mouseMoved',...pagePoint(pointer),buttons,modifiers:modifiers()});
      }
      break;
    }
    default: throw new Error('Unsupported browser action');
  }
}

let queue = Promise.resolve();
server = http.createServer((request,response)=>{
  response.setHeader('X-Maa-Controller','web-endfield');
  const deadline = Date.now()+3800;
  const run = async()=>{
    requestDeadline = deadline;
    try {
      await ensureBinding();
      if (request.method==='GET'&&request.url==='/health') {
        await geometry();
        response.writeHead(200,{'Content-Type':'application/json'}).end(JSON.stringify({ready:true,width:1280,height:720,session:browserSession,headless}));
      } else if (request.method==='POST'&&request.url==='/start') {
        const status = await startGame(await readCommand(request));
        response.writeHead(200,{'Content-Type':'application/json'}).end(JSON.stringify({status}));
      } else if (request.method==='GET'&&request.url==='/screenshot') {
        const capture = async () => {
          const result = await page('Runtime.evaluate', { expression: `(() => {
            if (${sessionEndedCheck}) return { sessionEnded: true };
            const media=document.querySelector('#WelinkGameVideo');
            if(!media)return null;
            const r=media.getBoundingClientRect(),width=media.videoWidth||media.width,height=media.videoHeight||media.height;
            const aligned=(actual,expected)=>Math.abs(actual-expected)<=1/32;
            const viewport = ${headless} ? Math.abs(innerWidth * devicePixelRatio - 1280) < 1 &&
                Math.abs(innerHeight * devicePixelRatio - 720) < 1 : innerWidth === 1280 && innerHeight === 720;
            if(!viewport||!aligned(r.x,0)||!aligned(r.y,0)||!aligned(r.width,innerWidth)||!aligned(r.height,innerHeight)||
              width<1280||height<720||Math.abs(width/height-16/9)>0.002||
              (media.tagName==='VIDEO'&&media.readyState<2))return null;
            if(media.tagName!=='CANVAS'&&media.tagName!=='VIDEO')throw new Error('Unsupported game renderer');
            if(media.tagName==='CANVAS'&&width===1280&&height===720)return { png:media.toDataURL('image/png'), innerWidth, innerHeight };
            // Resize before PNG encoding so discarded 1080p pixels never cross CDP/HTTP.
            const cacheKey=Symbol.for('maa.webcloud.capture');
            const image=globalThis[cacheKey]??=document.createElement('canvas');
            if(image.width!==1280||image.height!==720){image.width=1280;image.height=720;}
            const context=image.getContext('2d');
            context.imageSmoothingQuality='high';
            context.clearRect(0,0,1280,720);
            context.drawImage(media,0,0,1280,720);
            return { png:image.toDataURL('image/png'), innerWidth, innerHeight };
          })()`, returnByValue: true });
          if (result.exceptionDetails) throw new Error('Game canvas capture failed');
          if (result.result.value?.sessionEnded) throw new SessionEndedError();
          return result.result.value;
        };
        let frame = await capture();
        if (frame === null) {
          await geometry();
          frame = await capture();
        }
        const png = frame?.png;
        if(typeof png!=='string'||!png.startsWith('data:image/png;base64,')) throw new Error('Game canvas capture is unavailable');
        rememberScale(frame.innerWidth, frame.innerHeight);
        response.writeHead(200,{'Content-Type':'image/png','Cache-Control':'no-store'}).end(Buffer.from(png.split(',')[1],'base64'));
      } else if (request.method==='POST'&&request.url==='/action') {
        const command = await readCommand(request);
        const result = await page('Runtime.evaluate', { expression: sessionEndedCheck, returnByValue: true });
        if (result.exceptionDetails) throw new Error('Cannot check the cloud-game session');
        if (result.result.value) throw new SessionEndedError();
        await action(command);
        response.writeHead(200,{'Content-Type':'application/json'}).end('{"submitted":true}');
      } else response.writeHead(404).end();
    } catch(error) {
      const status = error instanceof SessionEndedError ? 'session-ended' : undefined;
      response.writeHead(503,{'Content-Type':'application/json'}).end(JSON.stringify({error:error.message,status,session:browserSession,headless}));
      if (request.url !== '/health' && status !== 'session-ended') console.error(error.message);
    } finally {
      requestDeadline = Infinity;
    }
  };
  queue=queue.then(run,run);
});
server.listen(13202,'127.0.0.1',()=>console.log('Maa web controller ready on 127.0.0.1:13202; game must be open at 1280x720'));
async function shutdown() {
  for (let contact=0;contact<3;contact++) if(buttons&masks[contact]) await action({type:'mouseUp',contact,...pointer});
  for (const key of [...heldKeys]) await action({type:'keyUp',key});
  server.close(); ws.close();
}
process.once('SIGINT',()=>shutdown().catch(console.error));
process.once('SIGTERM',()=>shutdown().catch(console.error));
