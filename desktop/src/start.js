const $ = (id) => document.getElementById(id);

function show(view) {
  for (const section of document.querySelectorAll('section')) section.classList.toggle('on', section.id === view);
}

function chosen() {
  return document.querySelector('input[name=source]:checked')?.value;
}

function addSource(file, note, checked) {
  const label = document.createElement('label');
  const radio = Object.assign(document.createElement('input'), { type: 'radio', name: 'source', value: file, checked });
  const text = document.createElement('span');
  const where = Object.assign(document.createElement('span'), { className: 'path', textContent: file });
  text.append(note, where);
  label.append(radio, text);
  $('list').prepend(label);
  $('bring').disabled = false;
}

async function open() {
  show('loading');
  $('loading-text').hidden = $('bar').hidden = false;
  $('loading-text').textContent = 'התוכנה נפתחת…';
  $('start-error').textContent = '';
  $('retry').hidden = true;
  await start.open();
}

start.onFailed((message) => {
  show('loading');
  $('loading-text').hidden = $('bar').hidden = true;
  $('start-error').textContent = message;
  $('retry').hidden = false;
});

$('retry').onclick = open;
$('go').onclick = open;
$('empty').onclick = open;

$('pick').onclick = async () => {
  const file = await start.pickFile();
  if (file) addSource(file, 'הקובץ שנבחר', true);
};

$('bring').onclick = async () => {
  const file = chosen();
  if (!file) return;
  show('loading');
  $('loading-text').textContent = 'הנתונים מועברים…';
  const result = await start.importFrom(file);
  if (!result.ok) {
    show('welcome');
    $('import-error').textContent = result.message;
    return;
  }
  $('summary').textContent = `${result.events} אירועים, ${result.dishes} מנות, ${result.products} מוצרים ו־${result.tools} כלים.`;
  show('done');
};

const view = location.hash.slice(1) || 'loading';
show(view);
if (view === 'welcome') {
  start.findPrevious().then((found) => {
    const when = new Intl.DateTimeFormat('he-IL', { dateStyle: 'short', timeStyle: 'short' });
    for (const { file, changed } of [...found].reverse()) {
      addSource(file, `שינוי אחרון: ${when.format(changed)}`, file === found[0].file);
    }
    $('hint').textContent = found.length > 1 ? 'נמצאו כמה עותקים. מסומן העותק שהשתנה אחרון.'
      : found.length ? '' : 'לא נמצאו נתונים במקומות הרגילים. אפשר לבחור קובץ, למשל גיבוי שהורד מהמערכת.';
  });
}
