"""Open the persistent Chrome game session and connect the existing Maa UI."""
import json
import argparse
import fcntl
import os
import subprocess
import time
from prepare_webcloud import (
    NODE, ROOT, WEB, account_settings, browser_running, close_browser, port_open,
    prepare_webcloud, probe, request, select_account,
)

APP = ROOT / 'build/MaaEndCloud.app'
API = 'http://127.0.0.1:12701/api/maa'
CONFIG = 'http://127.0.0.1:12701/api/config'
WEB_CONTROLLERS = {'MacOS-WebCloud', 'MacOS-WebCloud-Window'}
STOP_WAIT_SECONDS = 120


def close_webcloud(after_instance=None, after_task=None):
    _, account = account_settings()
    instance = account['instance']
    session_url = API + f'/instances/{instance}/webcloud-session'
    marked_closed = False
    automatic = after_task is not None
    if automatic and (instance != after_instance or not port_open(12701)):
        return
    if port_open(12701):
        instances = request(API + '/state')['instances']
        if automatic:
            config = request(CONFIG)
            selected = next((i for i in config['instances'] if i['id'] == instance), {})
            if selected.get('controllerName') != 'MacOS-WebCloud':
                return
            status = probe(WEB + '/health')
            if status and (not status.get('headless') or status.get('session') != account['session']):
                return
            # The last task callback may precede the tasker's idle flag.
            deadline = time.monotonic() + 8
            while instances.get(instance, {}).get('is_running'):
                pending = instances[instance]['task_run_state']['pending_task_ids']
                if pending[-1:] != [after_task] or time.monotonic() >= deadline:
                    return
                time.sleep(0.1)
                instances = request(API + '/state')['instances']
        running = {key for key, value in instances.items() if value.get('is_running')}
        if running:
            config = request(CONFIG)
            web_running = {item['id'] for item in config.get('instances', [])
                           if item['id'] in running and item.get('controllerName') in WEB_CONTROLLERS}
            if web_running - {instance}:
                raise RuntimeError('另一份 Maa 任务正在使用网页连接，未关闭。')
            if instance in web_running and not automatic:
                print('正在停止当前网页任务，停止后关闭云游戏。', flush=True)
                request(API + f'/instances/{instance}/tasks/stop', {})
                deadline = time.monotonic() + STOP_WAIT_SECONDS
                while request(API + '/state')['instances'].get(instance, {}).get('is_running'):
                    if time.monotonic() >= deadline:
                        raise RuntimeError('Maa 还在停止任务，请等任务停稳后再关闭游戏。')
                    time.sleep(0.25)
        if 'webcloud_closed' in instances.get(instance, {}):
            payload = {'closed': True}
            if automatic:
                payload['after_task'] = after_task
            marked_closed = request(session_url, payload).get('changed', False)
    if automatic and not marked_closed:
        return
    official_exit = None
    exit_reason = None
    if browser_running(account):
        try:
            result = subprocess.run([NODE, str(ROOT / 'tools/exit_webcloud.mjs'),
                                     str(ROOT / account['profile'])], capture_output=True,
                                    text=True, timeout=25)
            if result.returncode == 0:
                official_exit = result.stdout.strip()
            else:
                prefix = 'WEBCLOUD_EXIT: '
                exit_reason = next((line[len(prefix):] for line in result.stderr.splitlines()
                                    if line.startswith(prefix)), None)
        except subprocess.TimeoutExpired:
            exit_reason = '等待官网回应超时。'
        except OSError:
            exit_reason = '无法打开官网退出程序。'
    try:
        browser_closed = close_browser(account)
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError):
        if marked_closed:
            status = probe(WEB + '/health')
            if status and status.get('session') == account['session'] and status.get('ready'):
                request(session_url, {'closed': False}, timeout=15)
        raise
    if browser_closed:
        if official_exit == 'exited':
            print('已从官网退出云游戏并关闭专用浏览器，Maa 和网页登录资料已保留。', flush=True)
        elif official_exit == 'already-ended':
            print('官网显示云游戏已经结束，已关闭专用浏览器。Maa 和网页登录资料已保留。', flush=True)
        else:
            print('专用浏览器和截图连接已关闭，未收到官网退出确认。Maa 和网页登录资料已保留。', flush=True)
            if exit_reason:
                print(exit_reason, flush=True)
    else:
        print('网页版云终末地已处于关闭状态。', flush=True)


def main(args):
    os.chdir(ROOT)
    if args.close_after:
        instance, task = args.close_after
        close_webcloud(instance, int(task))
        return
    if args.close:
        close_webcloud()
        return
    state = probe(API + '/state')
    if state and any(item.get('is_running') for item in state['instances'].values()):
        print('Maa 正在运行任务，保持当前连接。')
        return
    select_account(args.account)
    _, account = account_settings()
    prepare_webcloud(wait_seconds=300, headed=args.headed)

    if state is None:
        subprocess.run(['open', '-g', str(APP)], check=True)
    for _ in range(30):
        state = probe(API + '/state')
        if state is not None and 'instances' in state:
            break
        time.sleep(1)
    else:
        raise RuntimeError('Maa 尚未启动完成，请稍后再试。')

    settings = ROOT / 'outputs/webcloud-session.json'
    config = request(CONFIG)
    previous_config = json.dumps(config)
    available = {item['id'] for item in config.get('instances', [])}
    instance = account['instance']
    if instance not in available:
        raise RuntimeError('请先在 Maa 界面选择用于网页版的任务标签。')
    selected = next(item for item in config['instances'] if item['id'] == instance)
    previous_controller = selected.get('controllerName')
    controller = 'MacOS-WebCloud-Window' if args.headed else 'MacOS-WebCloud'
    selected['controllerName'] = controller
    selected.setdefault('savedDevice', {})
    if not selected['savedDevice'].get('windowName') or previous_controller != controller:
        selected['savedDevice'] = {'windowName': f'Testing · {account["name"]}'}
    for task in selected.get('tasks', []):
        enabled = task.setdefault('enabledByController', {})
        if previous_controller:
            enabled.setdefault(previous_controller, task.get('enabled', False))
        enabled.setdefault('MacOS-WebCloud', enabled.get('MacOS-Front', task.get('enabled', False)))
        enabled.setdefault(controller, enabled['MacOS-WebCloud'])
        task['enabled'] = enabled[controller]
    config['lastActiveInstanceId'] = instance
    live = [NODE, str(ROOT / 'tools/maa_live.mjs')]
    if json.dumps(config) != previous_config:
        if previous_controller != controller and state['instances'].get(instance, {}).get('connected'):
            subprocess.run([*live, 'select-web-controller', instance], input=json.dumps(config),
                           text=True, check=True)
        else:
            request(CONFIG, config, method='PUT')
    if previous_controller == controller and state['instances'].get(instance, {}).get('webcloud_closed'):
        request(API + f'/instances/{instance}/webcloud-session', {'closed': False}, timeout=15)
    # Maa's connection panel already reconnects the saved device. A second
    # connection can replace the Tasker while the startup task is running.
    for _ in range(100):
        ready = request(API + '/state')['instances'].get(instance, {})
        if ready.get('connected'):
            break
        time.sleep(0.2)
    else:
        raise RuntimeError('Maa 未自动连上网页控制器，请在连接设置中重新连接。')
    if not ready.get('resource_loaded'):
        subprocess.run([*live, 'load-resource', instance], check=True)
    subprocess.run([*live, 'enter-world', instance], check=True)
    settings.write_text(json.dumps({'instance': instance, 'account': args.account or account_settings()[0]['active'], 'width': 1280, 'height': 720}, indent=2))
    print('Chrome 网页已接入 Maa，可在 Maa 中选择并开始任务。', flush=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--account', choices=['self', 'friend'])
    parser.add_argument('--headed', action='store_true', help='显示专用浏览器窗口以便手动登录')
    closing = parser.add_mutually_exclusive_group()
    closing.add_argument('--close', action='store_true', help='手动停止当前网页任务并关闭专用浏览器')
    closing.add_argument('--close-after', nargs=2, metavar=('INSTANCE', 'TASK_ID'))
    args = parser.parse_args()
    try:
        with (ROOT / 'build/webcloud-lifecycle.lock').open('a+') as lock:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                lock.seek(0)
                if args.close_after or (args.close and lock.read() == 'close'):
                    fcntl.flock(lock, fcntl.LOCK_EX)
                else:
                    raise RuntimeError('网页云游戏正在启动或关闭，请等当前操作完成。') from None
            lock.seek(0)
            lock.truncate()
            lock.write('close' if args.close or args.close_after else 'start')
            lock.flush()
            main(args)
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as error:
        print(f'操作未完成：{error}', flush=True)
        raise SystemExit(1)
