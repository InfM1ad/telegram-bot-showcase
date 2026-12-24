// Ближайший пример по косинусу частот символьных триграмм (TF-IDF).
// Всё обучение и распознавание выполняются в браузере.
function normalize(s) {
  return s.toLowerCase().replaceAll('ё','е').replace(/[^а-яa-z0-9 ]/g,' ').replace(/\s+/g,' ').trim();
}
function grams(s) {
  const count = new Map();
  for (const word of normalize(s).split(' ')) {
    if (word.length<2) continue;
    const padded=' '+word+' ';
    for(let i=0;i<word.length;i++){
      const g=padded.slice(i,i+3);
      count.set(g,1+(count.get(g)||0));
    }
  }
  return count;
}
function train(labels) {
  const samples=Object.entries(labels).flatMap(([label,txts])=>txts.map(t=>[label,grams(t)]));
  const freq=new Map();
  for(const [,v] of samples) for(const key of v.keys()) freq.set(key,(freq.get(key)||0)+1);
  function vector(v){
    let sum=0;
    for(const [g,n] of v){
      const w=n*Math.log((samples.length+1)/(1+(freq.get(g)||0)));
      v.set(g,w);sum+=w*w;
    }
    for(const [g,w] of v) v.set(g,w/(Math.sqrt(sum)||1));
    return v;
  }
  for(const [,v] of samples) vector(v);
  return text=>{
    const v=vector(grams(text));
    let best=.31, intent='other';
    for(const [label,sample] of samples){
      let dot=0;
      for(const [g,w] of sample) dot+=w*(v.get(g)||0);
      if(dot>best){best=dot;intent=label}
    }
    return intent;
  }
}
const classify=train(GUIDE.intents);
const money=n=>new Intl.NumberFormat('ru-RU').format(n)+' ₽';
const people=n=>n===1?'1 человек':n<5?n+' человека':n+' человек';
const quote=(r,n)=>n?people(n)+' · '+money(r.price*n)+' за всех':money(r.price)+' за человека';
function groupSize(s){
  s=s.replace(/(?:[а-я0-9]+) (?:дня|дней|день|ночи|ночей|тысяч|тыс|рублей|часа|часов)(?= |$)/g,'').trim();
  const words=[/^(один|одного|одну|одна|одному)$/, /^(двое|два|двух|двои[хм]|вдвоем|две)$/,
    /^(трое|трои[хм]|три|трех|втроем)$/, /^(четверо|четыре|четверых|вчетвером)$/,
    /^(пятеро|пять|пятерых|впятером)$/, /^(шестеро|шесть|шестерых)$/, /^(семеро|семь|семерых)$/, /^(восемь|восьмерых|восьмеро)$/];
  for(const w of s.split(' ')){
    const n=words.findIndex(re=>re.test(w));
    if(n>=0) return n+1;
  }
  const m=s.match(/(?:^| )(\d{1,2})(?: (?:чел|человек|человека|взрослых|туриста|гостей|места|мест|персоны)(?: |$)|$)/);
  return m?Number(m[1]):null;
}
function answer(profile,raw){
  const s=normalize(raw);
  const hits=GUIDE.routes.filter(r=>s.includes(r.stem));
  const size=groupSize(s);
  if(size!==null && (size<1||size>8)) return 'Здесь считаю туры для групп от 1 до 8 человек. Другой состав нужно согласовать с менеджером.';
  if(size)profile.size=size;
  if(hits.length===1)profile.route=hits[0];
  const r=profile.route;
  const n=profile.size;
  if(/не (хочу |нужно |надо )?(брони|оставл|оформ|запис|отправ)/.test(s))return 'Хорошо, ничего не оформляю. Могу рассказать о маршруте.';
  if(/(не напом|не надо напом|отмен.*напом|не пиши|^стоп$)/.test(s)){
    profile.due=false;
    return 'Напоминания выключены.';
  }
  if(/напомн/.test(s)){
    profile.action='remind';
    return 'Показать, как работает напоминание? Подтвердите ниже. Время в демо можно перемотать на сутки.';
  }
  if(/(брон|заявк|менеджер|запиши|заброни|оператор|берем|подтверждаю)/.test(s)||classify(s)==='lead'){
    if(!r)return 'Какое направление вас интересует? Карелия, Алтай или Дагестан?';
    if(!n)return 'Сколько человек поедет?';
    profile.action='lead';
    return r.name+' · '+r.days+'\n'+quote(r,n)+'.\nСоздать тестовую заявку для менеджера? Оплаты и брони не будет.';
  }
  let intent=classify(s);
  if(/(входит|включ|питан|перелет|билет|завтрак|обед|ужин|трансфер|прожива)/.test(s))intent='include';
  else if(/(программ|дней|что посмотр|откуда|длится|подробнее|маршрут тура)/.test(s))intent='trip';
  else if(/(места|наличи|выезд|когда |даты|числа)/.test(s))intent='dates';
  else if(hits.length>1||/сравн|дешев|все туры|все направ|куда еще|вариант/.test(s))intent='catalog';
  else if(size||hits.length)intent='price';
  if(intent==='include')return GUIDE.included;
  if(intent==='dates')return 'Точные даты и наличие мест уточняет менеджер. Могу подготовить заявку.';
  if(intent==='hello')return 'Здравствуйте! Скажите, куда хотите поехать и сколько вас будет. Я подберу тур и посчитаю стоимость.';
  if(intent==='thanks')return 'Пожалуйста! Если планы изменятся, просто напишите новое направление или число гостей.';
  if(intent==='catalog'||(!r&&['price','trip'].includes(intent))){
    return (n?'Стоимость для группы ('+people(n)+')':'Стоимость за человека')+'\n'+GUIDE.routes.map(t=>t.name+' · '+t.days+' · '+money(t.price*(n||1))).join('\n')+'\nКакой маршрут показать подробнее?';
  }
  if(r&&intent==='trip')return r.name+' · '+r.days+'. Старт — '+r.start+'.\n'+r.description;
  if(r&&intent==='price')return r.name+' · '+r.days+'\n'+quote(r,n)+'. '+(n?'':'Сколько человек поедет?');
  profile.unknown=true;
  return 'В базе нет точного ответа. Могу посчитать стоимость, рассказать о программе или подготовить заявку менеджеру.';
}
