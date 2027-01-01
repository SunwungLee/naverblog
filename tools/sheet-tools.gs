/**
 * 글감 관리 시트에 붙이는 구글 앱스 스크립트.
 * 1) 시트 메뉴 [블로그 도구] 에서 네이버 월 검색량과 연관 검색어를 채운다.
 * 2) PC 앱(app/)이 글감 탭을 읽고 쓰고, 완성본을 드라이브에 저장하는 연결 창구(doPost)가 된다. 설치: app/README.md
 *
 * 3) 상태를 '발행 완료' 로 바꾸면 발행일을 자동으로 적는다. (onEdit)
 * 4) 메뉴 [4. 발행 완료 폴더 표시 켜기] 를 한 번 누르면, '발행 완료' 글의 드라이브 글 폴더 이름 앞에 [삭제가능] 을 붙인다.
 *
 * - 네이버 검색광고 API(공식) 의 키워드 도구를 쓴다. 네이버 화면을 긁어 오지 않는다.
 * - 키는 사용자 본인의 구글 계정(UserProperties)에만 저장한다. 시트·저장소·AI 에는 남지 않는다.
 * - 블로그 탭(2행에 상태·글감 (검색어) 제목이 있는 탭. 예: 글로리파파_정보, 글로리파파_리뷰, 글로리파파_체험) 전부에서 상태가 대기·쓰기인 줄만 채운다.
 */
const NEEDED = ['상태', '글감 (검색어)'];
const RELATED_TAB = '검색어 자료';
const VOLUME = '월 검색량';
const HOST = 'https://api.searchad.naver.com';
const PATH = '/keywordstool';
const RELATED_MAX = 10;

function onOpen() {
  SpreadsheetApp.getUi().createMenu('블로그 도구')
    .addItem('1. 네이버 키 등록', 'saveKeys')
    .addItem('2. 검색량 채우기', 'fillVolumes')
    .addSeparator()
    .addItem('3. 앱 연결 키 만들기', 'makeAppKey')
    .addItem('4. 발행 완료 폴더 표시 켜기', 'setupFolderMarks')
    .addToUi();
}

/** 상태를 '발행 완료' 로 바꾸면 비어 있는 발행일에 오늘 날짜를 적는다. 이미 적힌 날짜는 고치지 않는다. (저장만 하면 작동) */
function onEdit(e) {
  const sheet = e.range.getSheet();
  const head = headers_(sheet);
  const status = head['상태'];
  const date = head['발행일'];
  if (!status || !date || status < e.range.getColumn() || status > e.range.getLastColumn()) return;
  const today = Utilities.formatDate(new Date(), 'Asia/Seoul', 'yyyy-MM-dd');
  for (let line = Math.max(3, e.range.getRow()); line <= e.range.getLastRow(); line++) {
    const cell = sheet.getRange(line, date);
    if (String(sheet.getRange(line, status).getValue()).trim() === '발행 완료' && cell.getValue() === '') cell.setValue(today);
  }
}

// ==================================================================== 발행 완료 폴더 표시
// onEdit(저장만 하면 작동)은 드라이브를 쓸 수 없다. 그래서 메뉴에서 설치형 트리거를 한 번 만든다.
const DONE_MARK = '[삭제가능] ';

/** 트리거를 만들고, 이미 '발행 완료' 인 줄의 폴더에도 표시한다. 여러 번 눌러도 트리거는 하나다. */
function setupFolderMarks() {
  const book = SpreadsheetApp.getActive();
  if (!ScriptApp.getProjectTriggers().some((t) => t.getHandlerFunction() === 'markFolders')) {
    ScriptApp.newTrigger('markFolders').forSpreadsheet(book).onEdit().create();
  }
  let count = 0;
  for (const sheet of book.getSheets()) {
    const head = headers_(sheet);
    if (!head['상태'] || !head['글 파일']) continue;
    for (let line = 3; line <= sheet.getLastRow(); line++) count += markFolder_(sheet, head, line);
  }
  SpreadsheetApp.getUi().alert('켰습니다. 지금 이름을 바꾼 폴더: ' + count + '개');
}

/** 설치형 트리거. 상태 칸을 고치면 그 줄의 폴더 이름을 맞춘다. */
function markFolders(e) {
  const sheet = e.range.getSheet();
  const head = headers_(sheet);
  const status = head['상태'];
  if (!status || !head['글 파일'] || status < e.range.getColumn() || status > e.range.getLastColumn()) return;
  for (let line = Math.max(3, e.range.getRow()); line <= e.range.getLastRow(); line++) markFolder_(sheet, head, line);
}

/**
 * '발행 완료' 면 글 폴더 이름 앞에 표시를 붙이고, 아니면 뗀다. 바꿨으면 1.
 * 글 폴더 = 완성본이 들어 있고, 블로그 이름 폴더 바로 아래에 있는 폴더. 그 밖의 폴더는 건드리지 않는다.
 */
function markFolder_(sheet, head, line) {
  const id = sheet.getRange(line, head['글 파일']).getFormula().match(/HYPERLINK\("[^"]*?([-\w]{25,})/i);
  if (!id) return 0;
  const done = String(sheet.getRange(line, head['상태']).getValue()).trim() === '발행 완료';
  const blog = sheet.getName().replace(/_(정보|리뷰|체험)$/, '');
  try {
    const folders = DriveApp.getFileById(id[1]).getParents();
    if (!folders.hasNext()) return 0;
    const folder = folders.next();
    const above = folder.getParents();
    if (!above.hasNext() || above.next().getName() !== blog) return 0;
    const name = folder.getName();
    const marked = name.indexOf(DONE_MARK) === 0;
    if (done === marked) return 0;
    folder.setName(done ? DONE_MARK + name : name.slice(DONE_MARK.length));
    return 1;
  } catch (err) {
    console.warn(sheet.getName() + ' ' + line + '행: ' + err); // 지웠거나 열 수 없는 파일
    return 0;
  }
}

function saveKeys() {
  const ui = SpreadsheetApp.getUi();
  const values = {};
  for (const [name, label] of [['customer', 'CUSTOMER_ID'], ['license', '액세스 라이선스'], ['secret', '비밀키']]) {
    const answer = ui.prompt('네이버 키 등록', label + ' 를 붙여 넣으세요.', ui.ButtonSet.OK_CANCEL);
    const text = answer.getResponseText().trim();
    if (answer.getSelectedButton() !== ui.Button.OK || !text) {
      ui.alert('등록을 멈췄습니다. 저장한 것은 없습니다.');
      return;
    }
    values[name] = text;
  }
  PropertiesService.getUserProperties().setProperties(values);
  ui.alert('등록했습니다. 이제 [2. 검색량 채우기] 를 누르세요.');
}

function fillVolumes() {
  const ui = SpreadsheetApp.getUi();
  const keys = PropertiesService.getUserProperties().getProperties();
  if (!keys.customer || !keys.license || !keys.secret) {
    ui.alert('먼저 [1. 네이버 키 등록] 을 해 주세요.');
    return;
  }
  const book = SpreadsheetApp.getActive();
  const blogs = book.getSheets().filter((s) => { const h = headers_(s); return NEEDED.every((name) => h[name]); });
  if (!blogs.length) {
    ui.alert('블로그 탭을 찾지 못했습니다. 2행 제목이 ' + NEEDED.join(', ') + ' 인지 확인해 주세요.');
    return;
  }
  const today = Utilities.formatDate(new Date(), 'Asia/Seoul', 'yyyy-MM-dd');
  const related = [];
  let done = 0;
  let error = '';
  for (const sheet of blogs) {
    const result = fillSheet_(sheet, keys, today, related);
    done += result.done;
    error = result.error;
    if (error) break;
  }
  if (related.length) writeRelated_(book, related);
  if (error) {
    ui.alert(error + (done ? '\n그 전까지 ' + done + '개는 채웠습니다.' : ''));
  } else {
    ui.alert(done + '개 글감의 검색량을 채웠습니다.' + (related.length ? ' 연관 검색어는 [' + RELATED_TAB + '] 탭에 있습니다.' : ''));
  }
}

/** 블로그 탭 하나를 채운다. 연관 검색어는 related 에 더한다. */
function fillSheet_(sheet, keys, today, related) {
  let head = headers_(sheet);
  if (!head[VOLUME]) {
    const at = head['글감 (검색어)'];
    sheet.insertColumnAfter(at);
    sheet.getRange(3, at + 1, sheet.getMaxRows() - 2, 1).clearDataValidations().setNumberFormat('#,##0');
    sheet.getRange(2, at + 1).setValue(VOLUME);
    head = headers_(sheet);
  }
  const rows = sheet.getDataRange().getValues();
  let done = 0;
  for (let i = 2; i < rows.length; i++) {
    const keyword = String(rows[i][head['글감 (검색어)'] - 1]).trim();
    const status = rows[i][head['상태'] - 1];
    if (!keyword || (status !== '대기' && status !== '쓰기')) continue;
    const result = lookup_(keyword, keys);
    if (result.error) return { done, error: result.error };
    const cell = sheet.getRange(i + 1, head[VOLUME]);
    if (result.self) {
      cell.setValue(total_(result.self)).setNote('최근 30일, ' + today + ' 확인\nPC ' + result.self.monthlyPcQcCnt + ', 모바일 ' + result.self.monthlyMobileQcCnt);
    } else {
      cell.setValue('자료 없음').setNote('네이버 키워드 도구에 없는 검색어, ' + today + ' 확인');
    }
    for (const r of result.related) {
      related.push([sheet.getName(), keyword, r.relKeyword, total_(r), r.compIdx || '', today]);
    }
    done++;
    Utilities.sleep(300);
  }
  return { done, error: '' };
}

function headers_(sheet) {
  const map = {};
  if (sheet.getLastColumn() < 1) return map; // 빈 탭
  sheet.getRange(2, 1, 1, sheet.getLastColumn()).getValues()[0].forEach((name, i) => { if (name) map[String(name).trim()] = i + 1; });
  return map;
}

function lookup_(keyword, keys) {
  const time = String(Date.now());
  const sign = Utilities.base64Encode(Utilities.computeHmacSha256Signature(time + '.GET.' + PATH, keys.secret));
  const plain = squash_(keyword); // 키워드 도구는 띄어쓰기 없는 검색어만 받는다
  const response = UrlFetchApp.fetch(HOST + PATH + '?showDetail=1&hintKeywords=' + encodeURIComponent(plain), {
    headers: { 'X-Timestamp': time, 'X-API-KEY': keys.license, 'X-Customer': keys.customer, 'X-Signature': sign },
    muteHttpExceptions: true,
  });
  const code = response.getResponseCode();
  if (code === 401 || code === 403) return { error: '네이버가 키를 거절했습니다. [1. 네이버 키 등록] 을 다시 해 주세요. (' + code + ')' };
  if (code === 429) return { error: '네이버가 잠시 막았습니다. 몇 분 뒤에 다시 눌러 주세요. (429)' };
  if (code === 400) return { self: null, related: [] }; // 받을 수 없는 검색어
  if (code !== 200) return { error: '네이버 응답 오류입니다. 잠시 뒤 다시 눌러 주세요. (' + code + ')' };
  const list = JSON.parse(response.getContentText()).keywordList || [];
  return {
    self: list.find((r) => squash_(r.relKeyword) === plain) || null,
    related: list.filter((r) => squash_(r.relKeyword) !== plain && typeof total_(r) === 'number')
      .sort((a, b) => total_(b) - total_(a)).slice(0, RELATED_MAX),
  };
}

function squash_(text) {
  return String(text).replace(/\s+/g, '').toUpperCase();
}

/** PC + 모바일. 10 미만은 네이버가 "< 10" 으로 준다. 둘 다 그러면 숫자로 바꾸지 않는다. */
function total_(r) {
  const known = [r.monthlyPcQcCnt, r.monthlyMobileQcCnt].filter((v) => typeof v === 'number');
  return known.length ? known.reduce((a, b) => a + b, 0) : '20 미만';
}

function writeRelated_(book, rows) {
  const sheet = book.getSheetByName(RELATED_TAB) || book.insertSheet(RELATED_TAB, book.getNumSheets());
  sheet.clearContents();
  const table = [['블로그', '글감', '연관 검색어', '월 검색량', '광고 경쟁도', '확인일']].concat(rows);
  sheet.getRange(1, 1, table.length, 6).setValues(table);
  sheet.getRange(1, 1, 1, 6).setFontWeight('bold').setBackground('#D9E7F7');
  sheet.getRange(2, 4, rows.length, 1).setNumberFormat('#,##0');
  sheet.setFrozenRows(1);
}

// ==================================================================== PC 앱 연결
// 웹 앱으로 배포하면 앱이 이 주소로 요청을 보낸다. 연결 키가 맞을 때만 일한다.
// 할 수 있는 일은 네 가지뿐이다: 글감 읽기, 글감 추가, 글감 고치기, 완성본 저장. 지우는 기능은 없다. (형식을 바꾸면 그 줄을 다른 형식의 탭으로 옮긴다)
const KEYWORD = '글감 (검색어)';
const EDITABLE = ['형식', KEYWORD, '내 메모', '글 제목', '상태'];
const WORK_FOLDER = '작업 파일 (지우지 마세요)';
const OLD_FOLDER = '이전 버전 (지워도 돼요)';

function makeAppKey() {
  const props = PropertiesService.getScriptProperties();
  const ui = SpreadsheetApp.getUi();
  if (props.getProperty('appKey')) {
    const answer = ui.alert('앱 연결 키', '이미 만든 키가 있습니다. 새로 만들면 예전 키는 못 씁니다. 새로 만들까요?', ui.ButtonSet.YES_NO);
    if (answer !== ui.Button.YES) return;
  }
  const key = (Utilities.getUuid() + Utilities.getUuid()).replace(/-/g, '');
  props.setProperty('appKey', key);
  const page = HtmlService.createHtmlOutput(
    '<p style="font-family:sans-serif">아래 키를 복사해 앱 [설정 → 구글 시트] 에 붙여 넣으세요. 다른 사람에게 보여주지 마세요.</p>' +
    '<input style="width:100%" readonly onclick="this.select()" value="' + key + '">').setWidth(480).setHeight(120);
  ui.showModalDialog(page, '앱 연결 키');
}

function doPost(e) {
  let out;
  try {
    const q = JSON.parse(e.postData.contents);
    const key = PropertiesService.getScriptProperties().getProperty('appKey');
    if (!key || q.key !== key) throw new Error('연결 키가 맞지 않습니다. 시트 메뉴 [블로그 도구 → 3. 앱 연결 키 만들기] 를 확인하세요.');
    out = Object.assign({ ok: true }, appAction_(q));
  } catch (err) {
    out = { ok: false, error: String((err && err.message) || err) };
  }
  return ContentService.createTextOutput(JSON.stringify(out)).setMimeType(ContentService.MimeType.JSON);
}

function appAction_(q) {
  if (q.action === 'list') return appList_(q);
  const lock = LockService.getScriptLock();
  lock.waitLock(20000);
  try {
    if (q.action === 'add') return appAdd_(q);
    if (q.action === 'update') return appUpdate_(q);
    if (q.action === 'publish') return appPublish_(q);
  } finally {
    SpreadsheetApp.flush();
    lock.releaseLock();
  }
  throw new Error('모르는 요청입니다: ' + q.action);
}

/** 리뷰형·체험형 탭 두 개(<블로그>_리뷰, <블로그>_체험). 정보형 탭은 앱이 고치지 않는다. */
const KIND_TABS = { '리뷰형': '_리뷰', '체험형': '_체험' };

function blogSheets_(blog) {
  return Object.keys(KIND_TABS).map((kind) => {
    const name = String(blog || '') + KIND_TABS[kind];
    const sheet = SpreadsheetApp.getActive().getSheetByName(name);
    const head = sheet ? headers_(sheet) : {};
    if (!sheet || !NEEDED.every((n) => head[n])) throw new Error('글감 탭을 찾지 못했습니다: ' + name);
    return { kind, sheet, head };
  });
}

/** 탭 하나의 줄. 형식 칸이 비어 있으면 탭 이름으로 채워서 돌려준다. */
function tabRows_(tab) {
  return readRows_(tab.sheet).map((r) => Object.assign(r, { '형식': tab.kind }));
}

function readRows_(sheet) {
  const head = headers_(sheet);
  const range = sheet.getDataRange();
  const shown = range.getDisplayValues();
  const formulas = range.getFormulas();
  const rows = [];
  for (let i = 2; i < shown.length; i++) {
    const row = {};
    for (const name in head) row[name] = shown[i][head[name] - 1];
    if (!row[KEYWORD].trim()) continue;
    if (head['글 파일']) {
      const link = formulas[i][head['글 파일'] - 1].match(/HYPERLINK\("([^"]+)"/i);
      row['글 파일'] = link ? link[1] : row['글 파일'];
    }
    row._line = i + 1;
    rows.push(row);
  }
  return rows;
}

function appList_(q) {
  const book = SpreadsheetApp.getActive();
  const info = book.getSheetByName(q.blog + '_정보');
  const forms = {};
  const formSheet = book.getSheetByName('메모 양식');
  if (formSheet) {
    formSheet.getDataRange().getDisplayValues().slice(2).forEach((r) => {
      const kind = r[0].split(' (')[0].trim();
      if (/형$/.test(kind)) forms[kind] = r[1];
    });
  }
  return {
    rows: blogSheets_(q.blog).reduce((all, tab) => all.concat(tabRows_(tab)), []),
    info: info ? readRows_(info).map((r) => ({ keyword: r[KEYWORD], title: r['글 제목'] || '' })) : [],
    forms: forms,
  };
}

/** 글감(검색어)으로 줄을 찾는다. 그래서 두 탭을 통틀어 같은 글감을 두 번 쓰지 않는다. */
function findRow_(tabs, q) {
  const was = String(q.was || '').trim();
  const found = [];
  tabs.forEach((tab) => tabRows_(tab).forEach((row) => { if (row[KEYWORD].trim() === was) found.push({ tab, row }); }));
  if (!found.length) throw new Error('"' + was + '" 글감을 시트에서 찾지 못했습니다. 새로고침해 주세요.');
  if (found.length > 1) throw new Error('"' + was + '" 글감이 시트에 ' + found.length + '줄 있습니다. 하나만 남겨 주세요.');
  return found[0];
}

/** 다른 줄에 이미 있는 글감이면 멈춘다. */
function unique_(tabs, keyword, own) {
  const word = String(keyword).trim();
  const taken = tabs.some((tab) => tabRows_(tab).some((r) =>
    r[KEYWORD].trim() === word && !(own && own.tab.kind === tab.kind && own.row._line === r._line)));
  if (taken) throw new Error('같은 글감이 이미 있습니다: ' + word);
}

function nextLine_(sheet) {
  const line = readRows_(sheet).reduce((m, r) => Math.max(m, r._line), 2) + 1;
  if (line > sheet.getMaxRows()) sheet.insertRowAfter(sheet.getMaxRows());
  return line;
}

/** 사람이 적은 글이 수식으로 바뀌지 않게 한다. */
function plain_(value) {
  const s = String(value === null || value === undefined ? '' : value);
  return /^[=+\-@]/.test(s) ? "'" + s : s;
}

function writeValues_(sheet, head, line, values) {
  for (const name in values) {
    if (EDITABLE.indexOf(name) < 0) throw new Error('앱이 고칠 수 없는 칸입니다: ' + name);
    if (!head[name]) throw new Error('시트에 "' + name + '" 열이 없습니다.');
  }
  for (const name in values) sheet.getRange(line, head[name]).setValue(plain_(values[name]));
}

function tabOf_(tabs, kind) {
  const tab = tabs.filter((t) => t.kind === kind)[0];
  if (!tab) throw new Error('형식은 리뷰형이나 체험형이어야 합니다: ' + kind);
  return tab;
}

function appAdd_(q) {
  const tabs = blogSheets_(q.blog);
  if (!String(q.values[KEYWORD] || '').trim()) throw new Error('키워드가 비어 있습니다.');
  const tab = tabOf_(tabs, q.values['형식']);
  unique_(tabs, q.values[KEYWORD]);
  writeValues_(tab.sheet, tab.head, nextLine_(tab.sheet), Object.assign({ '상태': '대기' }, q.values));
  return {};
}

function appUpdate_(q) {
  const tabs = blogSheets_(q.blog);
  const own = findRow_(tabs, q);
  const { tab, row } = own;
  if (KEYWORD in q.values) {
    if (!String(q.values[KEYWORD]).trim()) throw new Error('키워드가 비어 있습니다.');
    unique_(tabs, q.values[KEYWORD], own);
  }
  const to = '형식' in q.values ? tabOf_(tabs, q.values['형식']) : tab;
  if (to !== tab) checkSameColumns_(tab.sheet, to.sheet);
  writeValues_(tab.sheet, tab.head, row._line, q.values);
  if (to !== tab) moveRow_(tab.sheet, row._line, to.sheet);
  return {};
}

function checkSameColumns_(from, to) {
  if (JSON.stringify(headers_(from)) !== JSON.stringify(headers_(to))) {
    throw new Error('두 탭의 열이 달라 옮기지 못합니다. 열 순서를 같게 맞춰 주세요.');
  }
}

/** 형식을 바꾼 줄을 다른 형식의 탭 끝으로 옮긴다. */
function moveRow_(from, line, to) {
  from.getRange(line, 1, 1, from.getLastColumn()).copyTo(to.getRange(nextLine_(to), 1));
  from.deleteRow(line);
}

function childFolder_(parent, name) {
  const found = parent.getFoldersByName(name);
  return found.hasNext() ? found.next() : parent.createFolder(name);
}

/** 완성본(.html)은 글 제목 폴더에, 작업 파일(.zip)은 작업 파일 폴더에 올리고 줄을 갱신한다. 같은 제목의 옛 폴더는 지우지 않고 옮긴다. */
function appPublish_(q) {
  const { tab, row } = findRow_(blogSheets_(q.blog), q);
  const { sheet, head } = tab;
  for (const name of ['글 제목', '글 파일', '검토 점수', '완성일']) {
    if (!head[name]) throw new Error('시트에 "' + name + '" 열이 없습니다.');
  }
  const parents = DriveApp.getFileById(SpreadsheetApp.getActive().getId()).getParents();
  if (!parents.hasNext()) throw new Error('시트가 들어 있는 드라이브 폴더를 찾지 못했습니다.');
  const folder = childFolder_(parents.next(), q.blog);
  childFolder_(folder, WORK_FOLDER).createFile(Utilities.newBlob(Utilities.base64Decode(q.zip.base64), 'application/zip', q.zip.name));
  const title = q.html.name.replace(/\.html$/, '');
  for (const name of [title, DONE_MARK + title]) {
    const old = folder.getFoldersByName(name);
    while (old.hasNext()) old.next().moveTo(childFolder_(folder, OLD_FOLDER));
  }
  const file = folder.createFolder(title).createFile(Utilities.newBlob(Utilities.base64Decode(q.html.base64), 'text/html', q.html.name));
  const done = row['상태'] === '발행 완료' ? '발행 완료' : '발행 대기';
  writeValues_(sheet, head, row._line, { '글 제목': q.title, '상태': done });
  sheet.getRange(row._line, head['글 파일']).setFormula('=HYPERLINK("' + file.getUrl() + '","열기")');
  sheet.getRange(row._line, head['검토 점수']).setValue(q.score === null || q.score === undefined ? '' : q.score);
  sheet.getRange(row._line, head['완성일']).setValue(Utilities.formatDate(new Date(), 'Asia/Seoul', 'yyyy-MM-dd'));
  markFolder_(sheet, head, row._line);
  return { url: file.getUrl(), status: done };
}
