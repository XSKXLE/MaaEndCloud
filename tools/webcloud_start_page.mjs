// Evaluated in the official game page by both the controller and the exit command.
export function sessionHasEnded(text) {
  const compact = text.replace(/\s/g, '');
  return compact.includes('本次游戏已自动结束') ||
    (compact.includes('由于您长时间未操作') && compact.includes('知道了'));
}

export const sessionEndedCheck = `(${sessionHasEnded})(document.body?.innerText ?? '')`;

export function findStartControl(options, ended) {
  if (location.origin !== 'https://endfield.hypergryph.com' || location.pathname !== '/cloud' || !document.body) {
    return { status: 'waiting' };
  }
  const text = document.body.innerText.replace(/\s/g, '');
  let label = '开始游戏';
  let status = 'started';
  if (ended) {
    if (!options.allow_session_reset) return { status: 'session-ended' };
    label = '知道了';
    status = 'dismiss-ended';
  } else if (document.querySelector('#WelinkGameVideo')) {
    return { status: 'game' };
  } else if (/设备验证|验证码登录|扫码登录/.test(text)) {
    return { status: 'login' };
  } else if (text.includes('页面启动未完成，请检查网络后重新加载')) {
    if (!options.allow_page_reload) return { status: 'page-load-failed' };
    label = '重新加载';
    status = 'reload-page';
  } else if (text.includes('排队超时')) {
    if (!options.allow_queue_reset) return { status: 'queue-timeout' };
    label = '知道了';
    status = 'dismiss-timeout';
  } else if (/排队中|正在排队|取消排队|退出排队|前方(?:还)?有[\d,]+(?:人|位)|排队人数[:：]?[\d,]+/.test(text)) {
    return { status: 'queued' };
  } else if (!options.allow_start || /正在连接|正在启动/.test(text)) {
    return { status: 'waiting' };
  }
  const buttons = [...document.querySelectorAll('button,[role=button]')].filter(button =>
    (button.getAttribute('aria-label') || button.innerText).trim() === label &&
    !button.matches(':disabled,[aria-disabled=true]'));
  const points = buttons.flatMap(button => {
    const rect = button.getBoundingClientRect();
    const x = rect.x + rect.width / 2, y = rect.y + rect.height / 2;
    return rect.width && rect.height && button.contains(document.elementFromPoint(x, y)) ? [{ x, y }] : [];
  });
  return points.length === 1 ? { status, point: points[0] } : { status: 'waiting' };
}
