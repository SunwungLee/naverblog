/**
 * 글감 관리 시트에 붙이는 구글 앱스 스크립트.
 * 시트 메뉴 [블로그 도구] 에서 네이버 월 검색량과 연관 검색어를 채운다.
 *
 * - 네이버 검색광고 API(공식) 의 키워드 도구를 쓴다. 네이버 화면을 긁어 오지 않는다.
 * - 키는 사용자 본인의 구글 계정(UserProperties)에만 저장한다. 시트·저장소·AI 에는 남지 않는다.
 * - 블로그 탭(2행에 번호·상태·글감 (검색어) 제목이 있는 탭. 예: 글로리파파_정보, 글로리파파) 전부에서 상태가 대기·쓰기인 줄만 채운다.
 */
const NEEDED = ['번호', '상태', '글감 (검색어)'];
const RELATED_TAB = '검색어 자료';
const VOLUME = '월 검색량';
const HOST = 'https://api.searchad.naver.com';
const PATH = '/keywordstool';
const RELATED_MAX = 10;

function onOpen() {
  SpreadsheetApp.getUi().createMenu('블로그 도구')
    .addItem('1. 네이버 키 등록', 'saveKeys')
    .addItem('2. 검색량 채우기', 'fillVolumes')
    .addToUi();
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
      related.push([sheet.getName(), rows[i][head['번호'] - 1], keyword, r.relKeyword, total_(r), r.compIdx || '', today]);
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
  const table = [['블로그', '글감 번호', '글감', '연관 검색어', '월 검색량', '광고 경쟁도', '확인일']].concat(rows);
  sheet.getRange(1, 1, table.length, 7).setValues(table);
  sheet.getRange(1, 1, 1, 7).setFontWeight('bold').setBackground('#D9E7F7');
  sheet.getRange(2, 5, rows.length, 1).setNumberFormat('#,##0');
  sheet.setFrozenRows(1);
}
