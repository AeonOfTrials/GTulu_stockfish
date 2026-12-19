// Shared UI helpers: HTML escaping, toasts, modal dialogs and global error reporting.
// Loaded before every other script. Replaces alert() / confirm() / prompt().

function esc(value) {
  return String(value ?? '').replace(/[&<>"']/g, ch => (
    { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[ch]
  ));
}

function toast(message, kind = 'info', ms = null) {
  let stack = document.getElementById('toastStack');
  if (!stack) {
    stack = document.createElement('div');
    stack.id = 'toastStack';
    document.body.appendChild(stack);
  }
  const text = String(message);
  const key = kind + '|' + text;
  const last = stack.lastElementChild;
  if (last && last.dataset.key === key) {          // identical message (e.g. a failing poll): keep one toast
    clearTimeout(Number(last.dataset.timer));
    last.dataset.timer = String(setTimeout(() => last.remove(), ms ?? (kind === 'error' ? 9000 : 4500)));
    return last;
  }
  const el = document.createElement('div');
  el.className = 'toast toast-' + kind;
  el.dataset.key = key;
  el.setAttribute('role', kind === 'error' ? 'alert' : 'status');
  const msg = document.createElement('span');
  msg.className = 'toast-msg';
  msg.textContent = text;
  const close = document.createElement('button');
  close.type = 'button';
  close.className = 'toast-close';
  close.setAttribute('aria-label', 'Dismiss');
  close.textContent = '×';
  close.addEventListener('click', () => { clearTimeout(Number(el.dataset.timer)); el.remove(); });
  el.append(msg, close);
  el.dataset.timer = String(setTimeout(() => el.remove(), ms ?? (kind === 'error' ? 9000 : 4500)));
  stack.appendChild(el);
  while (stack.children.length > 4) stack.firstElementChild.remove();
  return el;
}

// Modal dialog. Resolves to true / false (confirm) or to the entered string / null (prompt).
function showModal({ title, message = '', confirmText = 'OK', cancelText = 'Cancel', danger = false, input = null }) {
  return new Promise(resolve => {
    const opener = document.activeElement;
    const backdrop = document.createElement('div');
    backdrop.className = 'modal-backdrop app-modal';
    backdrop.style.display = 'flex';
    const box = document.createElement('div');
    box.className = 'modal-box';
    box.setAttribute('role', 'dialog');
    box.setAttribute('aria-modal', 'true');
    const heading = document.createElement('h3');
    heading.className = 'modal-title';
    heading.id = 'modalTitle' + Date.now();
    heading.textContent = title;
    box.setAttribute('aria-labelledby', heading.id);
    box.appendChild(heading);
    if (message) {
      const p = document.createElement('p');
      p.className = 'modal-text';
      p.textContent = message;
      box.appendChild(p);
    }
    let field = null;
    if (input) {
      field = document.createElement('input');
      field.type = 'text';
      field.className = 'modal-input';
      field.value = input.value || '';
      field.placeholder = input.placeholder || '';
      field.setAttribute('aria-label', input.label || title);
      box.appendChild(field);
    }
    const actions = document.createElement('div');
    actions.className = 'modal-actions';
    const cancel = document.createElement('button');
    cancel.type = 'button';
    cancel.textContent = cancelText;
    const ok = document.createElement('button');
    ok.type = 'button';
    ok.className = danger ? 'btn-danger' : 'btn-primary';
    ok.textContent = confirmText;
    actions.append(cancel, ok);
    box.appendChild(actions);
    backdrop.appendChild(box);
    document.body.appendChild(backdrop);

    const finish = value => {
      document.removeEventListener('keydown', onKey, true);
      backdrop.remove();
      if (opener && opener.focus) opener.focus();
      resolve(value);
    };
    const accept = () => finish(field ? field.value : true);
    const reject = () => finish(field ? null : false);
    const onKey = ev => {
      if (ev.key === 'Escape') { ev.preventDefault(); reject(); }
      else if (ev.key === 'Enter' && ev.target !== cancel) { ev.preventDefault(); accept(); }
      else if (ev.key === 'Tab') {                  // keep focus inside the dialog
        const items = [field, cancel, ok].filter(Boolean);
        const i = items.indexOf(document.activeElement);
        const next = items[(i + (ev.shiftKey ? items.length - 1 : 1)) % items.length];
        ev.preventDefault();
        next.focus();
      }
    };
    document.addEventListener('keydown', onKey, true);
    ok.addEventListener('click', accept);
    cancel.addEventListener('click', reject);
    backdrop.addEventListener('mousedown', ev => { if (ev.target === backdrop) reject(); });
    (field || ok).focus();
    if (field) field.select();
  });
}

// Function declarations, not consts: the Preact modules reach these through window.
function confirmModal(opts) { return showModal(opts); }
function promptModal(opts) { return showModal({ ...opts, input: { value: opts.value, placeholder: opts.placeholder, label: opts.label } }); }

// Anything that slips through (a failed fetch nobody caught, a script error) is shown instead of vanishing.
window.addEventListener('unhandledrejection', ev => {
  const reason = ev.reason;
  toast((reason && reason.message) ? reason.message : String(reason), 'error');
});
window.addEventListener('error', ev => {
  if (ev.error) toast('Unexpected UI error: ' + ev.error.message, 'error');
});
