export type LiveSchedule = {from:string;through:string;slots:string[]};
const offset=9*3600000, grace=45*60000;
const dayKst=(ms:number)=>new Date(ms+offset).toISOString().slice(0,10);
const fmt=(ms:number)=>new Intl.DateTimeFormat('ko-KR',{timeZone:'Asia/Seoul',month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit',hourCycle:'h23'}).format(ms)+' KST';

export function liveStatus(now:number, observed?:string, calendar?:LiveSchedule) {
  const stamp=Date.parse(observed || '');
  const today=dayKst(now);
  // Older reports have no exchange calendar. Show the pattern with a
  // qualification, without asserting a missed slot on a potential holiday.
  if (!calendar || today<calendar.from || today>calendar.through) {
    const slots:number[]=[];
    for(let d=0;d<8;d++){
      const day=dayKst(now+d*86400000);
      const weekday=new Date(day).getUTCDay();
      if(weekday===0 || weekday===6) continue;
      slots.push(...[9,11,13,15].map(h=>Date.parse(day+'T'+String(h).padStart(2,'0')+':30:00+09:00')));
    }
    const next=slots.find(t=>t>now);
    const prefix=Number.isFinite(stamp)&&dayKst(stamp)<today?'직전 거래일 자료 · ':'';
    return {message:prefix+(next!==undefined?'다음 정규 시간 '+fmt(next)+' (휴장일 제외)':'정규 발행 일정 확인 필요'),warning:false};
  }
  const slots=calendar.slots.map(s=>Date.parse(s)).filter(Number.isFinite).sort((a,b)=>a-b);
  const todays=slots.filter(t=>dayKst(t)===today);
  const due=todays.filter(t=>t<=now).at(-1);
  const next=slots.find(t=>t>now);
  const nextText=next===undefined?'다음 일정 확인 필요':'다음 발행 예정 '+fmt(next);
  if(due!==undefined && !(stamp>=due)){
    const waiting=now-due<grace;
    return {message:`${fmt(due)} 장중 브리핑 ${waiting?'발행 대기':'예정 시각 경과 · 새 자료 미확인'} · ${nextText}`,warning:!waiting};
  }
  const label=!todays.length?'국내 정규장 발행 일정 없음 · ':due===undefined?'직전 거래일 자료 · ': '';
  return {message:label+nextText,warning:false};
}

export function quoteDelay(key:string, stamp?:string, reportTime?:string) {
  const mins=(Date.parse(reportTime||'')-Date.parse(stamp||''))/60000;
  // Only continuously quoted FX is judged here; completed overseas
  // sessions should not be mislabeled just because their hours differ.
  return key==='usdkrw' && Number.isFinite(mins) && mins>=20 ? `관측 종료 대비 약 ${Math.floor(mins)}분 이전 값` : '';
}
