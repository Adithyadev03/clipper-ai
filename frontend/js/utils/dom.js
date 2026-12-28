/**
 * DOM utility helpers for ClipperAI SPA
 */

/**
 * Shorthand for document.querySelector
 * @param {string} selector
 * @param {Document|HTMLElement} parent
 * @returns {HTMLElement|null}
 */
export function qs(selector, parent = document) {
  return parent.querySelector(selector);
}

/**
 * Shorthand for document.querySelectorAll returning an Array
 * @param {string} selector
 * @param {Document|HTMLElement} parent
 * @returns {HTMLElement[]}
 */
export function qsa(selector, parent = document) {
  return Array.from(parent.querySelectorAll(selector));
}

/**
 * Attach event listener shorthand
 * @param {EventTarget} element
 * @param {string} event
 * @param {Function} handler
 * @param {boolean|object} [options]
 * @returns {Function} Unsubscribe function
 */
export function on(element, event, handler, options = false) {
  if (!element) return () => {};
  element.addEventListener(event, handler, options);
  return () => element.removeEventListener(event, handler, options);
}

/**
 * Create DOM element with attributes and children
 * @param {string} tag
 * @param {object} [attrs={}]
 * @param {Array<string|Node>|string|Node} [children=[]]
 * @returns {HTMLElement}
 */
export function createElement(tag, attrs = {}, children = []) {
  const el = document.createElement(tag);

  for (const [key, value] of Object.entries(attrs)) {
    if (value === null || value === undefined) continue;

    if (key === 'className' || key === 'class') {
      el.className = value;
    } else if (key === 'style' && typeof value === 'object') {
      Object.assign(el.style, value);
    } else if (key.startsWith('on') && typeof value === 'function') {
      const eventName = key.slice(2).toLowerCase();
      el.addEventListener(eventName, value);
    } else if (key === 'dataset' && typeof value === 'object') {
      Object.assign(el.dataset, value);
    } else if (typeof value === 'boolean') {
      if (value) el.setAttribute(key, '');
    } else {
      el.setAttribute(key, value);
    }
  }

  const childList = Array.isArray(children) ? children : [children];
  for (const child of childList) {
    if (child === null || child === undefined) continue;
    if (child instanceof Node) {
      el.appendChild(child);
    } else {
      el.appendChild(document.createTextNode(String(child)));
    }
  }

  return el;
}

/**
 * Convert HTML string template into an HTMLElement
 * @param {string} htmlString
 * @returns {HTMLElement}
 */
export function html(htmlString) {
  const template = document.createElement('template');
  template.innerHTML = htmlString.trim();
  return template.content.firstElementChild;
}

/**
 * Show element
 * @param {HTMLElement} el
 * @param {string} [display='block']
 */
export function show(el, display = '') {
  if (el) {
    el.style.display = display;
  }
}

/**
 * Hide element
 * @param {HTMLElement} el
 */
export function hide(el) {
  if (el) {
    el.style.display = 'none';
  }
}

/**
 * Toggle element display
 * @param {HTMLElement} el
 */
export function toggle(el) {
  if (el) {
    el.style.display = el.style.display === 'none' ? '' : 'none';
  }
}

/**
 * Show a toast notification
 * @param {string} message
 * @param {'info'|'success'|'error'} [type='info']
 * @param {number} [duration=3500]
 */
export function showToast(message, type = 'info', duration = 3500) {
  let container = qs('#toast-container');
  if (!container) {
    container = createElement('div', { id: 'toast-container', class: 'toast-container' });
    document.body.appendChild(container);
  }

  const icons = {
    info: 'ℹ️',
    success: '✅',
    error: '❌'
  };

  const toast = html(`
    <div class="toast toast-${type}" role="status">
      <span class="toast-icon">${icons[type] || '✨'}</span>
      <span class="toast-message">${escapeHtml(message)}</span>
      <button class="toast-close" aria-label="Close notification">&times;</button>
    </div>
  `);

  container.appendChild(toast);

  let isDismissed = false;
  const dismiss = () => {
    if (isDismissed) return;
    isDismissed = true;
    toast.style.opacity = '0';
    toast.style.transform = 'translateY(10px)';
    toast.style.transition = 'all 0.2s ease';
    setTimeout(() => {
      toast.remove();
    }, 200);
  };

  const closeBtn = qs('.toast-close', toast);
  if (closeBtn) {
    closeBtn.addEventListener('click', dismiss);
  }

  if (duration > 0) {
    setTimeout(dismiss, duration);
  }
}

/**
 * Simple HTML escaping
 * @param {string} str
 * @returns {string}
 */
export function escapeHtml(str) {
  if (!str) return '';
  return String(str)
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#039;');
}
