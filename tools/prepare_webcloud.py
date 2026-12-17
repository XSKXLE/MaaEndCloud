"""Reuse the dedicated Chrome for Testing session and prepare its Maa bridge."""
from pathlib import Path
import fcntl
import json
import os
import shutil
import socket
import subprocess
import time
import urllib.error
import urllib.parse
import urllib.request

ROOT = Path(__file__).resolve().parents[1]
CLI = ROOT / 'dependencies/agent-browser/agent-browser'
CHROME = ROOT / 'dependencies/chrome-for-testing/156.0.8078.80/chrome-mac-arm64/Google Chrome for Testing.app/Contents/MacOS/Google Chrome for Testing'
ACCOUNTS = ROOT / 'build/webcloud-accounts.json'
NODE = shutil.which('node') or str(Path.home() / '.cache/codex-runtimes/codex-primary-runtime/dependencies/node/bin/node')
WEB = 'http://127.0.0.1:13202'
URL = 'https://endfield.hypergryph.com/cloud'
QUEUE_LIMIT_MINUTES = 60
GAME_LOAD_SECONDS = 180
BROWSER_ENV = {**os.environ, 'AGENT_BROWSER_IDLE_TIMEOUT_MS': '86400000'}


def request(url, body=None, timeout=10, method=None):
    data = None if body is None else json.dumps(body).encode()
    req = urllib.request.Request(url, data=data, headers={'Content-Type': 'application/json'}, method=method)
    local_http = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    with local_http.open(req, timeout=timeout) as response:
        return json.load(response)


def probe(url):
    try:
        return request(url, timeout=5)
    except urllib.error.HTTPError as error:
        return json.load(error)
    except (urllib.error.URLError, TimeoutError):
        return None


def account_settings():
    settings = json.loads(ACCOUNTS.read_text())
    return settings, settings['accounts'][settings['active']]


def port_open(port):
    try:
        with socket.create_connection(('127.0.0.1', port), timeout=0.5):
            return True
    except ConnectionRefusedError:
        return False
    except TimeoutError:
        return True


def browser_running(account):
    profile_arg = '--user-data-dir=' + str(ROOT / account['profile'])
    processes = subprocess.run(['ps', '-axo', 'args='], capture_output=True,
                               text=True, check=True).stdout.splitlines()
    return any(line.startswith(str(CHROME) + ' ') and (profile_arg + ' ') in (line + ' ')
               for line in processes)


def close_browser(account):
    if not browser_running(account) and not port_open(13202):
        return False
    status = probe(WEB + '/health')
    if status and status.get('session') not in (None, account['session']):
        raise RuntimeError('网页桥连接的是另一份浏览器资料，未关闭。')
    subprocess.run([str(CLI), '--session', account['session'], '--json', 'close'],
                   capture_output=True, text=True, timeout=15, env=BROWSER_ENV)
    deadline = time.monotonic() + 8
    while True:
        if not browser_running(account) and not port_open(13202):
            return True
        if time.monotonic() >= deadline:
            raise RuntimeError('专用浏览器或网页桥尚未关闭，请稍后重试。')
        time.sleep(0.2)


def select_account(name):
    settings, current = account_settings()
    if name is None or name == settings['active']:
        return
    if name not in settings['accounts']:
        raise RuntimeError('没有找到这个账号的浏览器资料。')
    close_browser(current)
    settings['active'] = name
    ACCOUNTS.write_text(json.dumps(settings, ensure_ascii=False, indent=2) + '\n')


def browser(*args, mute=False):
    _, account = account_settings()
    env = BROWSER_ENV
    if mute:
        flags = env.get('AGENT_BROWSER_ARGS', '')
        env = {**env, 'AGENT_BROWSER_ARGS': (flags + '\n--mute-audio').strip()}
    result = subprocess.run([str(CLI), '--session', account['session'], '--json', *args],
                            capture_output=True, text=True, timeout=35, env=env)
    if result.returncode:
        raise RuntimeError((result.stderr or result.stdout).strip() or '启动专用浏览器失败')
    value = json.loads(result.stdout)
    if not value.get('success'):
        raise RuntimeError(value.get('error', '浏览器连接失败'))
    return value['data']


def open_cloud_page(launch, *, mute):
    def on_cloud_page():
        current = browser(*launch, 'get', 'url', mute=mute)
        url = urllib.parse.urlsplit(current.get('url', ''))
        return url._replace(query='', fragment='').geturl().rstrip('/') == URL

    if on_cloud_page():
        return
    try:
        browser(*launch, 'open', URL, mute=mute)
    except (RuntimeError, subprocess.TimeoutExpired) as error:
        # A navigation timeout can arrive after the official page has already opened.
        if 'timed out' not in str(error).lower() or not on_cloud_page():
            raise


def prepare_webcloud(wait_seconds=45, *, headed=None):
    # Maa's automatic connection and the task button can arrive together.
    # Only the owner may launch Chrome, bind the bridge or click start.
    with (ROOT / 'build/webcloud-prepare.lock').open('a+') as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            print('网页版正在连接，等待同一次启动完成。', flush=True)
            fcntl.flock(lock, fcntl.LOCK_SH)
            _, account = account_settings()
            status = probe(WEB + '/health')
            if not status or not status.get('ready') or status.get('session') != account['session']:
                raise RuntimeError('本次网页连接未成功，请查看首次连接的提示。')
            if headed is not None and status.get('headless') != (not headed):
                raise RuntimeError('已启动的网页版模式与所选控制器不符，请重新连接。')
            return
        _prepare_webcloud(wait_seconds, headed)


def _prepare_webcloud(wait_seconds, headed):
    _, account = account_settings()
    profile = ROOT / account['profile']
    status = probe(WEB + '/health')
    if status and status.get('session') != account['session']:
        raise RuntimeError('网页桥仍连接另一份账号资料，请用对应账号的启动入口切换。')
    if status and headed is not None and status.get('headless') != (not headed):
        state = probe('http://127.0.0.1:12701/api/maa/state')
        if state and any(instance.get('is_running') for instance in state.get('instances', {}).values()):
            raise RuntimeError('请先停止正在运行的 Maa 任务，再切换网页版模式。')
        close_browser(account)
        status = None
    if status and status.get('ready'):
        return
    if headed is None:
        headed = status is not None and status.get('headless') is False
    if not CLI.exists() or not CHROME.exists() or not Path(NODE).exists():
        raise RuntimeError('缺少已配置的 Chrome 或本地浏览器运行组件。')
    os.chdir(ROOT)
    launcher = None
    if status is None:
        launch = ['--headed', str(headed).lower(), '--profile', str(profile),
                  '--executable-path', str(CHROME)]
        open_cloud_page(launch, mute=not headed)
        with (ROOT / 'outputs/webcloud-bridge.log').open('ab') as log:
            launcher = subprocess.Popen([NODE, str(ROOT / 'tools/webcloud_bridge.mjs')], cwd=ROOT,
                                        stdout=log, stderr=subprocess.STDOUT, start_new_session=True,
                                        env={**BROWSER_ENV, 'MAA_WEBCLOUD_SESSION': account['session']})

    deadline = time.monotonic() + wait_seconds
    start_requested = False
    queued_since = None
    loading = False
    queue_reset = False
    session_reset = False
    page_reloaded = False
    start = None
    print(f'正在连接{account["name"]}的云游戏。', flush=True)
    while time.monotonic() < deadline:
        if launcher is not None and launcher.poll() is not None:
            raise RuntimeError('网页桥退出。详情见 outputs/webcloud-bridge.log。')
        status = probe(WEB + '/health')
        if status and status.get('session') == account['session']:
            if status.get('headless') != (not headed):
                raise RuntimeError('专用浏览器运行模式与所选控制器不符。请用“关闭网页版.command”关闭后重新连接。')
            if status.get('ready'):
                return
            start = request(WEB + '/start', {
                'allow_start': not start_requested,
                'allow_queue_reset': not queue_reset,
                'allow_session_reset': not session_reset,
                'allow_page_reload': not page_reloaded,
            }, timeout=5).get('status')
            if start == 'queued':
                now = time.monotonic()
                if queued_since is None:
                    queued_since = now
                    next_report = now + 60
                    print(f'官网正在排队，排到后自动连接，最多等待 {QUEUE_LIMIT_MINUTES} 分钟。', flush=True)
                elapsed = now - queued_since
                if elapsed >= QUEUE_LIMIT_MINUTES * 60:
                    raise RuntimeError(f'官网仍在排队，Maa 已等待 {QUEUE_LIMIT_MINUTES} 分钟。可重新连接继续等待。')
                if now >= next_report:
                    print(f'官网仍在排队，已等待 {int(elapsed // 60)} 分钟。', flush=True)
                    next_report = now + 60
                # Only a positive queue signal renews the normal game-loading window.
                deadline = now + wait_seconds
                loading = False
                start_requested = True
            elif start == 'login':
                if not headed:
                    raise RuntimeError('云游戏需要登录或设备验证。请打开“登录网页版.command”处理。')
            elif start == 'started':
                start_requested = True
            elif start == 'reload-page':
                page_reloaded = True
                start_requested = False
                print('官网提示页面启动未完成，已点击重新加载。', flush=True)
            elif start == 'dismiss-ended':
                session_reset = True
                start_requested = False
                loading = False
                deadline = time.monotonic() + max(wait_seconds, GAME_LOAD_SECONDS)
                print('上次云游戏因闲置结束，已确认提示，正在重新进入。', flush=True)
            elif start == 'dismiss-timeout':
                queue_reset = True
                start_requested = False
                deadline = time.monotonic() + wait_seconds
                print('官网排队超时，重新排队一次。', flush=True)
            elif start == 'queue-timeout' and start_requested:
                raise RuntimeError('官网排队超时。请稍后重新启动网页版。')
            elif start == 'session-ended' and start_requested:
                raise RuntimeError('重新进入后官网再次提示会话已结束。请稍后重新启动网页版。')
            elif not loading and (start == 'game' or queued_since is not None):
                deadline = time.monotonic() + max(wait_seconds, GAME_LOAD_SECONDS)
                loading = True
                print('正在等待云游戏画面就绪。', flush=True)
        remaining = deadline - time.monotonic()
        if remaining > 0:
            time.sleep(min(1, remaining))
    if start == 'page-load-failed':
        raise RuntimeError('游戏官网重新加载后仍提示页面启动未完成。')
    if start == 'game':
        raise RuntimeError('游戏已启动，画面仍未达到 1280×720 的识别要求。')
    raise RuntimeError('尚未进入游戏。进入后可在 Maa 中重新连接网页版。')


def main(headed):
    try:
        prepare_webcloud(headed=headed)
        print('Chrome 网页控制器已就绪。', flush=True)
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as error:
        print(f'连接未完成：{error}', flush=True)
        raise SystemExit(1)


if __name__ == '__main__':
    import argparse

    parser = argparse.ArgumentParser()
    parser.add_argument('--headed', action='store_true', help='显示专用浏览器窗口以便手动登录')
    main(parser.parse_args().headed)
