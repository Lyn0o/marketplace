
"use strict";
const $ = id => document.getElementById(id);
let token = null, user = null, registration = false, products = [], selected = null, subscriptions = [], currentView = 'catalog', activeSubscription = null;
const labels = {ACTIVE:'Активна',PAUSED:'На паузе',CANCELLED:'Отменена',PAST_DUE:'Требует внимания',COMPLETED:'Завершён',COMPENSATED:'Компенсирован',NEW:'Создание заказа',ORDER_CREATED:'Ожидание оплаты',CHARGED:'Оплата получена',ORDER_PAID:'Оформление доставки',DELIVERY_BOOKED:'Доставка оформлена',COMPENSATING:'Возврат и отмена',SCHEDULED:'Доставка запланирована',DELIVERED:'Доставлен',SENT:'Доставлено',QUEUED:'В очереди'};
const visuals = {101:['☕','#e6dbc9','Мягкий вкус, свежая обжарка'],102:['🍵','#dfe7d4','Четыре повода замедлиться'],103:['🥜','#eaddcb','Перекус с пользой каждый день'],104:['🥣','#ece2cc','Вкусное начало утра'],105:['🧴','#e0e6df','Простая забота о вашем доме'],106:['🐾','#e7dce4','Для самого любимого друга']};
const money = x => new Intl.NumberFormat('ru-RU',{style:'currency',currency:'RUB',maximumFractionDigits:0}).format(x);
const date = x => new Date(x*1000).toLocaleString('ru-RU',{day:'numeric',month:'long',hour:'2-digit',minute:'2-digit'});
const escape = x => String(x ?? '').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
let toastTimer;
function toast(message){ $('toast').textContent=message; clearTimeout(toastTimer); toastTimer=setTimeout(()=>$('toast').textContent='',7000); }
async function api(path,method='GET',body){
 const headers={}; if(token) headers.Authorization='Bearer '+token; if(body) headers['Content-Type']='application/json';
 const response=await fetch('/api'+path,{method,headers,body:body?JSON.stringify(body):undefined});
 let data;try{data=await response.json();}catch{throw Error('Сервис вернул некорректный ответ');}
 if(!response.ok){let detail=typeof data.detail==='string'?data.detail:'Проверьте введённые данные';if(response.status===401)detail='Войдите в аккаунт';throw Error(detail+' (HTTP '+response.status+')');} return data;
}
async function guard(fn,button){ if(button)button.disabled=true;try{await fn();}catch(e){toast(e.message);}finally{if(button)button.disabled=false;} }
function cardEmpty(text){return '<div class="empty">'+escape(text)+'</div>';}
function badge(status){return '<span class="badge '+(['PAST_DUE','COMPENSATED','COMPENSATING'].includes(status)?'warn':'')+'">'+escape(labels[status]||status)+'</span>';}
function renderProducts(){
 const term=$('search').value.toLowerCase();
 const found=products.filter(p=>p.name.toLowerCase().includes(term));
 $('products').innerHTML=found.map(p=>{const [icon,color,description]=visuals[p.id]||['📦','#e8ecdf','Товары для ваших привычек'];return '<article class="product"><div class="product-art" style="--tint:'+color+'"><span aria-hidden="true">'+icon+'</span></div><h3>'+escape(p.name)+'</h3><small>'+escape(description)+'</small><div class="product-foot"><b>'+money(p.price)+'</b><button class="outline" data-buy="'+p.id+'">Подписаться</button></div></article>';}).join('')||cardEmpty('По вашему запросу ничего не найдено.');
}
function checkout(id){
 selected=products.find(p=>p.id===Number(id));
 if(!token){$('auth').showModal();toast('Войдите, чтобы оформить подписку');return;}
 $('chosen-name').textContent=selected.name;$('quantity').value=1;$('checkout-error').textContent='';updateTotal();$('checkout').showModal();
}
function updateTotal(){if(selected)$('total').textContent=money(selected.price*Number($('quantity').value))+' за каждый заказ';}
async function view(name){
 if(name!=='catalog'&&!token){$('auth').showModal();return;}
 currentView=name;
 for(const section of document.querySelectorAll('.view'))section.hidden=section.id!==name;
 if(name==='account')await loadSubscriptions();
 if(name==='delivery')await loadDeliveries();
 if(name==='notifications')await loadMessages();
 if(name==='admin')await loadAdmin();
}
async function loadSubscriptions(){
 subscriptions=(await api('/subscriptions/')).subscriptions;
 $('subscriptions').innerHTML=subscriptions.map(s=>'<article class="card"><div class="card-head"><div><h3>'+escape(s.productName)+'</h3><p>'+s.quantity+' шт. · '+money(s.amount)+' · каждые '+s.intervalDays+' дней</p></div>'+badge(s.status)+'</div><p>Следующий заказ — '+date(s.nextAt)+'</p><p>'+escape(s.address)+'</p><div class="actions"><button class="outline" data-detail="'+s.id+'">Заказы и события</button>'+(s.status!=='CANCELLED'?'<button class="outline" data-status="'+s.id+'" data-value="'+(s.status==='ACTIVE'?'PAUSED':'ACTIVE')+'">'+(s.status==='ACTIVE'?'Пауза':'Возобновить')+'</button><button class="text" data-status="'+s.id+'" data-value="CANCELLED">Отменить подписку</button>':'')+(s.status==='ACTIVE'?'<button class="primary" data-renew="'+s.id+'">Заказать сейчас</button>':'')+'</div></article>').join('')||cardEmpty('У вас пока нет подписок. Выберите первый набор в каталоге.');
 if(activeSubscription)await details(activeSubscription);
}
async function details(id){
 activeSubscription=id;const s=await api('/subscriptions/'+id);
 $('details').hidden=false;
 $('details').innerHTML='<div class="card-head"><h2>История подписки</h2>'+badge(s.status)+'</div><p>'+escape(s.productName)+'</p><h3>Регулярные заказы</h3>'+s.cycles.map(c=>'<div class="event">'+badge(c.stage)+' <b>Цикл '+c.cycle_number+'</b><p>'+escape(c.id)+'</p>'+(c.error?'<p>'+escape(c.error)+'</p>':'')+'</div>').join('')+'<h3>Журнал событий</h3><div class="events">'+s.events.map(e=>'<div class="event"><b>v'+e.version+' · '+escape(e.kind)+'</b><p>'+date(e.created)+'</p></div>').join('')+'</div>';
}
async function loadDeliveries(){
 const data=await api('/delivery/');
 $('deliveries').innerHTML=data.deliveries.map(d=>'<article class="card"><div class="card-head"><h3>Заказ '+escape(d.order_id.slice(0,8))+'</h3>'+badge(d.status)+'</div><p>'+escape(d.address)+'</p><p>Оформлена '+date(d.created)+'</p>'+(user.role==='admin'&&d.status!=='DELIVERED'?'<button class="outline" data-complete="'+d.order_id+'">Подтвердить вручение</button>':'')+'</article>').join('')||cardEmpty('Здесь появятся доставки после оплаты заказа.');
}
async function loadMessages(){
 const data=await api('/notifications/messages');
 $('messages').innerHTML=data.messages.map(m=>'<article class="card"><div class="card-head"><h3>'+escape(m.event==='CycleFailed'?'Заказ отменён':m.event==='DeliveryCompleted'?'Заказ доставлен':'Заказ готовится к доставке')+'</h3>'+badge(m.status)+'</div><p>'+escape(m.message)+'</p><small>'+date(m.created)+' · '+escape(m.order_id.slice(0,8))+'</small></article>').join('')||cardEmpty('Пока нет уведомлений.');
}
async function loadAdmin(){
 subscriptions=(await api('/subscriptions/')).subscriptions;
 const selectedId=$('admin-sub').value;
 $('admin-sub').replaceChildren(...subscriptions.filter(s=>s.status!=='CANCELLED').map(s=>new Option(s.productName+' · '+s.id.slice(0,8),s.id)));
 if(subscriptions.some(s=>s.id===selectedId))$('admin-sub').value=selectedId;
 const [stats,breaker,charges]=await Promise.all([api('/analytics/summary'),api('/payments/breaker'),api('/payments/charges')]);
 $('admin-result').innerHTML='<div class="card"><h3>Заказов '+stats.total_orders+' · оплачено '+money(stats.paid_amount)+'</h3><p>Сумма аналитики учитывает исторические оплаты. Возвраты показаны в реестре Payment.</p><p>Circuit Breaker — '+escape(breaker.state)+'; ошибок '+breaker.failures+'</p><details><summary>Реестр платежей и возвратов</summary><pre>'+escape(JSON.stringify(charges.charges.slice(0,20),null,2))+'</pre></details></div>';
}
document.addEventListener('click',event=>{
 const button=event.target.closest('button');if(!button)return;
 if(button.dataset.view)guard(()=>view(button.dataset.view));
 if(button.dataset.close)$(button.dataset.close).close();
 if(button.dataset.buy)checkout(button.dataset.buy);
 if(button.dataset.detail)guard(()=>details(button.dataset.detail),button);
 if(button.dataset.status)guard(async()=>{await api('/subscriptions/'+button.dataset.status,'PATCH',{status:button.dataset.value});await loadSubscriptions();toast('Подписка обновлена');},button);
 if(button.dataset.renew)guard(async()=>{await api('/subscriptions/'+button.dataset.renew+'/renew','POST');await loadSubscriptions();await details(button.dataset.renew);toast('Новый заказ передан в обработку');},button);
 if(button.dataset.complete)guard(async()=>{await api('/delivery/'+button.dataset.complete+'/complete','POST');await loadDeliveries();},button);
});
$('auth-button').onclick=()=>{if(token){token=null;user=null;activeSubscription=null;$('auth-button').textContent='Войти';$('admin-nav').hidden=true;view('catalog');toast('Вы вышли из аккаунта');}else $('auth').showModal();};
$('toggle-auth').onclick=()=>{registration=!registration;$('auth-title').textContent=registration?'Создать аккаунт':'Войти в аккаунт';$('toggle-auth').textContent=registration?'У меня есть аккаунт':'Создать аккаунт';$('auth-error').textContent='';};
$('auth-form').onsubmit=async event=>{
 event.preventDefault();const button=event.submitter;button.disabled=true;$('auth-error').textContent='';
 try{const credentials={email:$('email').value.trim(),password:$('password').value};if(registration)await api('/auth/register','POST',credentials);const result=await api('/auth/login','POST',credentials);token=result.access_token;user=await api('/auth/me');user.role=user.role||'user';$('password').value='';$('auth').close();$('auth-button').textContent='Выйти';$('admin-nav').hidden=user.role!=='admin';toast('Вы вошли в аккаунт');if(selected)checkout(selected.id);else await view('account');}catch(e){$('auth-error').textContent=e.message;}finally{button.disabled=false;}
};
$('checkout-form').onsubmit=async event=>{
 event.preventDefault();const button=event.submitter;button.disabled=true;$('checkout-error').textContent='';
 try{const s=await api('/subscriptions/','POST',{productId:selected.id,quantity:Number($('quantity').value),intervalDays:Number($('period').value),address:$('address').value.trim()});$('checkout').close();selected=null;await view('account');await details(s.id);toast('Подписка оформлена. Обрабатываем первый заказ.');}catch(e){$('checkout-error').textContent=e.message;}finally{button.disabled=false;}
};
$('scenario').onsubmit=async event=>{
 event.preventDefault();guard(async()=>{const mode=$('scenario-mode').value;await api('/subscriptions/'+$('admin-sub').value+'/demo-cycle','POST',{paymentMode:mode==='delivery'?'success':mode,deliveryFailure:mode==='delivery'});toast('Проверочный цикл запущен. Результат появится в истории подписки.');},event.submitter);
};
$('admin-nav').onclick=()=>guard(()=>view('admin'));
$('admin-refresh').onclick=()=>guard(loadAdmin);
$('refresh').onclick=()=>guard(loadSubscriptions);
$('quantity').oninput=updateTotal;$('search').oninput=renderProducts;
guard(async()=>{products=(await api('/catalog/store')).products;renderProducts();});
setInterval(()=>{if(token&&currentView==='account')guard(loadSubscriptions);},4000);
