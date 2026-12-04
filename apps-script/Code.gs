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
    const codex = parsed.codex || parsed.codex_usage || parsed.codexUsage || parsed;
    props.setProperties({CODEX_RAW:raw, CODEX_USAGE:JSON.stringify(codex), CODEX_UPDATED_AT:new Date().toISOString()});
    return json_({ok:true, savedAt:props.getProperty('CODEX_UPDATED_AT')});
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
  const payload = {
    ok:true, updated_at:new Date().toISOString(), timezone:tz,
    today_label:weekdayVi_(start)+' · '+Utilities.formatDate(start,tz,'dd/MM/yyyy'),
    calendar_today_label:weekdayVi_(start)+' '+Utilities.formatDate(start,tz,'dd/MM'),
    tomorrow_label:weekdayVi_(tomorrow),
    calendar:{today:calendarEvents_(calendar,start,tomorrow,tz),tomorrow:calendarEvents_(calendar,tomorrow,afterTomorrow,tz)},
    tasks:openTasks_(tz),
    codex:parseStored_(props.getProperty('CODEX_USAGE')),
    codex_raw:props.getProperty('CODEX_RAW') || '',
    codex_updated_at:props.getProperty('CODEX_UPDATED_AT') || null
  };
  return json_(payload);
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
