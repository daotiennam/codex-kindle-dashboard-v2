/**
 * Codex KingCarAuto Kindle dashboard data bridge.
 * Set INGEST_TOKEN and READ_TOKEN in Project Settings > Script properties.
 * Enable the Advanced Google service "Tasks API" and its Cloud API.
 */
function doPost(e) {
  const props = PropertiesService.getScriptProperties();
  const expected = props.getProperty('INGEST_TOKEN');
  const supplied = e && e.parameter && e.parameter.token;
  if (!expected || supplied !== expected) return json_({ok:false, error:'unauthorized'});
  try {
    const raw = e.postData && e.postData.contents || '';
    const parsed = JSON.parse(raw);
    const savedAt = new Date().toISOString();
    const updates = {};
    const claude = parsed.claude || parsed.claude_usage || parsed.claudeUsage;
    const codex = parsed.codex || parsed.codex_usage || parsed.codexUsage;
    if (claude && typeof claude === 'object') {
      updates.CLAUDE_RAW = JSON.stringify(claude);
      updates.CLAUDE_USAGE = JSON.stringify(claude);
      updates.CLAUDE_UPDATED_AT = savedAt;
    }
    if (codex && typeof codex === 'object') {
      updates.CODEX_RAW = JSON.stringify(codex);
      updates.CODEX_USAGE = JSON.stringify(codex);
      updates.CODEX_UPDATED_AT = savedAt;
    }
    // Backward compatibility with the old single-provider collector.
    if (!Object.keys(updates).length && parsed && typeof parsed === 'object' && parsed.windows) {
      updates.CODEX_RAW = raw;
      updates.CODEX_USAGE = JSON.stringify(parsed);
      updates.CODEX_UPDATED_AT = savedAt;
    }
    if (!Object.keys(updates).length) return json_({ok:false, error:'no usage providers supplied'});
    props.setProperties(updates);
    return json_({ok:true, savedAt:savedAt, providers:Object.keys(updates)});
  } catch (err) {
    return json_({ok:false, error:String(err)});
  }
}

function doGet(e) {
  const props = PropertiesService.getScriptProperties();
  const token = e && e.parameter && e.parameter.token;
  // GitHub Actions uses READ_TOKEN. Local Codex ingestion is protected by
  // the existing DPAPI-protected INGEST_TOKEN. Both paths require a secret token.
  const readToken = props.getProperty('READ_TOKEN');
  const ingestToken = props.getProperty('INGEST_TOKEN');
  if ((!readToken || token !== readToken) && (!ingestToken || token !== ingestToken))
    return json_({ok:false, error:'unauthorized'});
  const now = new Date();
  const tz = 'Asia/Ho_Chi_Minh';
  const localParts = Utilities.formatDate(now, tz, 'yyyy-MM-dd').split('-');
  const start = new Date(Date.UTC(Number(localParts[0]), Number(localParts[1])-1,
                                  Number(localParts[2])) - 7*60*60*1000);
  const tomorrow = new Date(start.getTime() + 24*60*60*1000);
  const afterTomorrow = new Date(tomorrow.getTime() + 24*60*60*1000);
  const calendar = CalendarApp.getDefaultCalendar();
  const pos = getPosOrders_(props);
  const payload = {
    ok:true, updated_at:new Date().toISOString(), timezone:tz,
    today_label:weekdayVi_(start)+' · '+Utilities.formatDate(start,tz,'dd/MM/yyyy'),
    calendar_today_label:weekdayVi_(start)+' '+Utilities.formatDate(start,tz,'dd/MM'),
    tomorrow_label:weekdayVi_(tomorrow),
    calendar:{today:calendarEvents_(calendar,start,tomorrow,tz),tomorrow:calendarEvents_(calendar,tomorrow,afterTomorrow,tz)},
    tasks:openTasks_(tz),
    claude:parseStored_(props.getProperty('CLAUDE_USAGE')),
    claude_updated_at:props.getProperty('CLAUDE_UPDATED_AT') || null,
    codex:parseStored_(props.getProperty('CODEX_USAGE')),
    codex_raw:props.getProperty('CODEX_RAW') || '',
    codex_updated_at:props.getProperty('CODEX_UPDATED_AT') || null,
    pos:pos
  };
  return json_(payload);
}

/** Read-only server-side POS polling. Never return/store the API key in JSON. */
function getPosOrders_(props) {
  const shopId = props.getProperty('POS_SHOP_ID') || '1290034790';
  const apiKey = props.getProperty('POS_API_KEY');
  const cached = parseStored_(props.getProperty('POS_ORDERS_CACHE'));
  if (!apiKey) return Object.assign({}, cached, {error:'Thiếu POS_API_KEY trong Script Properties'});

  const fields = ['id','status','status_name','inserted_at','partner','money_to_collect'];
  const query = [
    'api_key=' + encodeURIComponent(apiKey),
    'page_size=20', 'page_number=1',
    'option_sort=inserted_at_desc', 'include_removed=0'
  ].concat(fields.map(function(field) { return 'fields%5B%5D=' + encodeURIComponent(field); })).join('&');
  const url = 'https://pos.pages.fm/api/v1/shops/' + encodeURIComponent(shopId) + '/orders?' + query;
  try {
    const response = UrlFetchApp.fetch(url, {method:'get', muteHttpExceptions:true, headers:{Accept:'application/json'}});
    const code = response.getResponseCode();
    if (code < 200 || code >= 300) {
      // Do not include the response body: it can contain account details or request URLs.
      return Object.assign({}, cached, {error:'Pancake API trả HTTP ' + code});
    }
    const body = JSON.parse(response.getContentText());
    if (body.success === false || !Array.isArray(body.data))
      return Object.assign({}, cached, {error:'Pancake API không trả danh sách đơn hợp lệ'});
    // Match the POS COD footer: sum COD amounts for confirmed orders among the
    // 15 rows shown on the Kindle. Individual order amounts stay private.
    const visibleOrders = body.data.slice(0, 15);
    const confirmedOrders = visibleOrders.filter(function(order) {
      return Number(order.status) === 1;
    });
    const hasAllCodAmounts = confirmedOrders.every(function(order) {
      return order.money_to_collect != null && isFinite(Number(order.money_to_collect));
    });
    const codTotal = hasAllCodAmounts ? confirmedOrders.reduce(function(sum, order) {
      return sum + Number(order.money_to_collect);
    }, 0) : null;
    const orders = body.data.map(function(order) {
      const partner = order.partner || {};
      return {
        id:String(order.id == null ? '' : order.id),
        status:order.status,
        status_name:order.status_name || '',
        inserted_at:order.inserted_at || '',
        carrier:partner.partner_name || ''
      };
    });
    const result = {
      orders:orders,
      total_entries:Number(body.total_entries || orders.length),
      total_sales:codTotal == null ? null : Math.round(codTotal),
      sales_order_count:confirmedOrders.length,
      updated_at:new Date().toISOString()
    };
    props.setProperty('POS_ORDERS_CACHE', JSON.stringify(result));
    return result;
  } catch (err) {
    // Keep the last good snapshot so transient network errors do not blank the Kindle.
    return Object.assign({}, cached, {error:'Không lấy được dữ liệu POS; đang giữ bản gần nhất'});
  }
}

function calendarEvents_(calendar, from, to, tz) {
  return calendar.getEvents(from,to).map(function(ev) {
    return {time:ev.isAllDayEvent()?'Cả ngày':Utilities.formatDate(ev.getStartTime(),tz,'HH:mm'),title:ev.getTitle()};
  });
}

function weekdayVi_(date) {
  return ['Chủ Nhật','Thứ Hai','Thứ Ba','Thứ Tư','Thứ Năm','Thứ Sáu','Thứ Bảy'][date.getDay()];
}

function openTasks_(tz) {
  const result=[];
  const todayKey=Utilities.formatDate(new Date(),tz,'yyyyMMdd');
  let listPageToken;
  do {
    const listPage=Tasks.Tasklists.list({maxResults:100,pageToken:listPageToken});
    (listPage.items || []).forEach(function(list) {
      let pageToken;
      do {
        const page=Tasks.Tasks.list(list.id,{maxResults:100,showCompleted:false,showHidden:false,pageToken:pageToken});
        (page.items || []).forEach(function(task) {
          if (task.status==='completed') return;
          const dueKey=task.due ? Utilities.formatDate(new Date(task.due),tz,'yyyyMMdd') : null;
          result.push({title:task.title || '(không có tiêu đề)',completed:false,overdue:!!(dueKey && dueKey<todayKey),due:task.due || null,list:list.title});
        });
        pageToken=page.nextPageToken;
      } while(pageToken);
    });
    listPageToken=listPage.nextPageToken;
  } while(listPageToken);
  result.sort(function(a,b){return Number(b.overdue)-Number(a.overdue);});
  return result;
}

function parseStored_(value) {
  if (!value) return {};
  try { return JSON.parse(value); } catch (_) { return {}; }
}

function json_(value) {
  return ContentService.createTextOutput(JSON.stringify(value)).setMimeType(ContentService.MimeType.JSON);
}
