const $=id=>document.getElementById(id);
let profile,historyLog,engine,version=0,tab=0,waiting=false;
function item(parent,type,text,cls=''){
  const node=document.createElement(type);
  node.className=cls;node.textContent=text;parent.append(node);return node;
}
function button(parent,label,fn){
  const btn=item(parent,'button',label);
  btn.onclick=fn;
}
function add(text,kind='bot'){
  item($('log'),'div',text,kind==='event'?'event':'bubble '+kind);
  $('log').scrollTop=$('log').scrollHeight;
  if(kind!=='event')historyLog.push({role:kind==='me'?'user':'assistant',content:text});
}
function admin(){
  [...$('tabs').children].forEach((b,i)=>b.setAttribute('aria-pressed',String(i===tab)));
  const panel=$('admin');panel.replaceChildren();
  const p=text=>item(panel,'p',text);
  const a=profile;
  if(tab===0){
    p('01   Вы  ·  '+a.status+'   —   '+(a.route?.name||'тур не выбран')+
      '\n02   Маша  ·  Заявка   —   Дагестан\n03   Лев  ·  Выбирает   —   Алтай');
    p('Два последних клиента вымышлены.');
  }else if(tab===1){
    p('Проверьте ответ бота без отправки клиенту.');
    const box=item(panel,'textarea','Что входит в стоимость тура?');
    box.setAttribute('aria-label','Проверочный вопрос');box.maxLength=350;box.rows=2;
    const run=async()=>{
      if(!box.value.trim()||waiting)return;
      const copy={...profile,action:null,unknown:false};
      const response=answer(copy,box.value);
      result.textContent='Подбираю ответ…';
      result.textContent=await withModel(copy,box.value,response,[]);
    };
    button(panel,'Проверить',run);
    const result=p('');
  }else{
    p('Предпросмотр рассылки тем, кто ещё выбирает тур. Доставки нет.');
    const box=item(panel,'textarea','Помочь с выбором маршрута? Могу сравнить туры по цене и длительности.');
    box.setAttribute('aria-label','Текст рассылки');box.maxLength=400;box.rows=3;
    button(panel,'Показать получателей',()=>{
      result.textContent=box.value.trim()?'Получатели: '+(a.status==='Выбирает'?'Вы, Лев':'Лев')+'\n«'+box.value.trim()+'»\nОтправлено 0 сообщений.':'Введите текст.';
    });
    const result=p('');
    box.oninput=()=>result.textContent='';
  }
}
function draw(){
  const {route:r,size:n,due,status,action}=profile;
  $('status').textContent=status;$('status').className=status==='Заявка'?'ready':'';
  const card=$('card');card.replaceChildren();
  for(const [k,v] of [['Направление',r?.name||'Не выбрано'],['Гости',n?people(n):'Уточняем'],['Стоимость',r&&n?money(r.price*n):'—']]){
    item(card,'dt',k);item(card,'dd',v);
  }
  const time=$('timer');time.replaceChildren();
  if(due){
    item(time,'p','Запланировано одно напоминание через 24 часа.');
    button(time,'Показать через 24 ч',()=>{
      if(waiting)return;
      profile.due=false;profile.notified=true;
      add('Прошли сутки · симуляция','event');
      add('Вернёмся к поездке? '+(r?r.name+' · '+quote(r,n)+'. ':'')+'Могу ответить на вопросы или подготовить заявку.');
      draw();
    });
    button(time,'Отменить',()=>{profile.due=false;draw()});
  }else{
    time.textContent=status==='Заявка'?'Заявка создана в демо. Напоминаний нет.':profile.notified?'Напоминание показано один раз.':'Напоминания только по просьбе клиента.';
  }
  const chips=$('chips');chips.replaceChildren();
  if(action){
    button(chips,action==='lead'?'Создать заявку':'Да, напомнить',()=>{
      if(waiting)return;
      profile.action=null;
      add(action==='lead'?'Создать заявку':'Да, напомнить','me');
      if(action==='lead'){
        profile.status='Заявка';profile.due=false;
        add('Тестовая заявка №01 создана. Проверьте карточку менеджера. Бронирования и списания денег нет.');
      }else{
        profile.due=true;profile.notified=false;
        add('Напомню через сутки. Для проверки нажмите «Показать через 24 ч» в карточке менеджера.');
      }
      draw();
    });
    button(chips,'Отмена',()=>{profile.action=null;add('Отмена','me');add('Хорошо, ничего не меняю.');draw()});
  }else{
    const options=!r?['Хочу в Карелию на двоих','Алтай','Дагестан','Сравнить туры']:
      [n===3?'А на двоих?':'А на троих?','Что входит?','Программа тура','Оставить заявку','Сравнить туры'];
    if(r&&status!=='Заявка'&&!due)options.push('Напомни завтра');
    for(const text of options)button(chips,text,()=>send(text));
  }
  if(tab===0)admin();
  else if(tab===2&&$('admin').lastElementChild)$('admin').lastElementChild.textContent='';
}
async function withModel(state,text,fallback,history){
  if(!engine||state.action||/напом|стоп|заявк|брон/i.test(text))return fallback;
  const facts=GUIDE.routes.map(r=>r.name+' '+r.days+' '+r.description+' Старт '+r.start+' '+quote(r,state.size)).join('\n');
  try{
    const response=await engine.chat.completions.create({messages:[
      {role:'system',content:'Ты Ася, консультант по турам. Ответь коротко на русском языке. Используй только эти сведения. Не подтверждай оплату или бронирование. Если данных нет, предложи задать вопрос менеджеру.\n'+facts+'\n'+GUIDE.included+
        '\nВыбрано: '+(state.route?.name||'ничего')+'. '+(state.unknown?'':('Основа ответа: '+fallback))},
      ...history.slice(-6),{role:'user',content:text}],max_tokens:140,temperature:0.2});
    const result=response.choices[0].message.content.trim();
    return result||fallback;
  }catch{
    $('progress').textContent='Ошибка модели. Использую локальный каталог.';
    $('load').textContent='Включить Qwen';
    engine=null;$('mode').textContent='Локальный классификатор';$('load').disabled=false;
    return fallback;
  }
}
async function send(raw){
  const text=raw.trim();if(!text||waiting)return;
  const before=historyLog.slice(), request=version;
  $('line').value='';add(text,'me');
  const next={...profile,action:null,unknown:false};
  const base=answer(next,text);
  if(next.status==='Новый'||next.route!==profile.route||next.size!==profile.size)next.status='Выбирает';
  if(next.status==='Заявка'&&next.action){
    next.action=null;add('Заявка уже создана. Выберите другой тур или измените число гостей для нового расчёта.');draw();return;
  }
  waiting=true;$('send').querySelector('button').disabled=true;
  const pending=item($('log'),'div','Ася печатает…','event');
  $('log').scrollTop=$('log').scrollHeight;
  const reply=await withModel(next,text,base,before);
  pending.remove();
  if(request!==version)return;
  waiting=false;$('send').querySelector('button').disabled=false;
  profile=next;add(reply);draw();
}
function reset(){
  version++;waiting=false;tab=0;
  profile={route:null,size:null,due:false,status:'Новый'};
  historyLog=[];$('log').replaceChildren();$('line').value='';
  $('send').querySelector('button').disabled=false;
  add('Здравствуйте! Я Ася. Помогу подобрать тур по России. Куда хотите поехать и сколько вас будет?');
  draw();
}
$('send').onsubmit=e=>{e.preventDefault();send($('line').value)};
$('reset').onclick=reset;
[...$('tabs').children].forEach((b,i)=>b.onclick=()=>{tab=i;admin()});
$('load').onclick=async()=>{
  if(engine){
    const old=engine;engine=null;
    $('mode').textContent='Локальный классификатор';$('load').textContent='Включить Qwen';
    $('progress').textContent='Модель отключена.';await old.unload();return;
  }
  const info=$('progress');
  $('load').disabled=true;
  try{
    const gpu=await navigator.gpu?.requestAdapter();
    if(!gpu)throw Error('gpu');
    info.textContent='Загружаю WebLLM…';
    const {CreateMLCEngine}=await import('https://cdn.jsdelivr.net/npm/@mlc-ai/web-llm@0.2.89/lib/index.js');
    const format=gpu.features.has('shader-f16')?'q4f16_1':'q4f32_1';
    engine=await CreateMLCEngine('Qwen2.5-1.5B-Instruct-'+format+'-MLC',{
      initProgressCallback:p=>{info.textContent=p.text}
    });
    $('mode').textContent='Qwen2.5 · на этом устройстве';
    info.textContent='Модель готова. Для цен сверяйтесь с карточкой менеджера.';
    $('load').textContent='Отключить Qwen';
  }catch(e){
    info.textContent=(e.message==='gpu'?'WebGPU недоступен.':'Не удалось загрузить модель.')+' Демо продолжит работу с локальным классификатором.';
  }finally{$('load').disabled=false}
};
reset();
