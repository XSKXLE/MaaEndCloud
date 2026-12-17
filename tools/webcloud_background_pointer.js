(() => {
  if (location.origin !== 'https://endfield.hypergryph.com' || location.pathname !== '/cloud' ||
      Object.hasOwn(document, 'pointerLockElement')) return;

  // Maa sends camera motion directly to this page. A native pointer lock would
  // also capture the Mac user's mouse while another application has focus.
  let locked = document.pointerLockElement;
  if (locked) document.exitPointerLock();
  const changed = () => document.dispatchEvent(new Event('pointerlockchange'));
  Object.defineProperty(document, 'pointerLockElement', { get: () => locked, configurable: true });
  Object.defineProperty(Element.prototype, 'requestPointerLock', {
    configurable: true, writable: true,
    async value() {
      if (!this.isConnected) throw new DOMException('Element is detached', 'InvalidStateError');
      locked = this;
      queueMicrotask(changed);
    },
  });
  Object.defineProperty(document, 'exitPointerLock', {
    configurable: true, value() {
      if (!locked) return;
      locked = null;
      queueMicrotask(changed);
    },
  });
})();
