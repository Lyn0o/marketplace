"use strict";

const $ = id => document.getElementById(id);
const action = name => document.querySelector('[data-action="' + name + '"]');
const state = { buyer: null, admin: null, items: [], order: null };
const sleep = ms => new Promise(resolve => setTimeout(resolve, ms));
let busy = false;

function record(path, response, data, elapsed, method) {
    const row = document.createElement('details');
    const caption = document.createElement('summary');
    caption.textContent = method + ' ' + path + ' · ' + response + ' · ' + elapsed + ' мс';
    const body = document.createElement('pre');
    body.textContent = JSON.stringify(data, (key, value) => key === 'access_token' ? '[скрыт]' : value, 2);
    row.append(caption, body);
    $('log').prepend(row);
    if ($('log').children.length > 40) $('log').lastElementChild.remove();
}

async function api(path, {body, token, expect = [200]} = {}) {
    const headers = {};
    if (token) headers.Authorization = 'Bearer ' + token;
    if (body) headers['Content-Type'] = 'application/json';
    const method = body ? 'POST' : 'GET';
    const start = performance.now();
    const response = await fetch('/api' + path, { method, headers, body: body && JSON.stringify(body) });
    const raw = await response.text();
    let data;
    try { data = JSON.parse(raw); } catch { data = raw; }
    record(path, response.status, data, Math.round(performance.now() - start), method);
    if (!expect.includes(response.status)) throw new Error('HTTP ' + response.status + ' · ' + path);
    return { status: response.status, data };
}

async function run(task) {
    if (busy) return;
    busy = true;
    $('status').textContent = 'Выполняется запрос…';
    try { $('status').textContent = await task(); }
    catch (error) { $('status').textContent = 'Проверка прервана · ' + error.message; }
    finally { busy = false; }
}

const handlers = {
    async buyer() {
        const credentials = { email: 'demo-' + crypto.randomUUID() + '@example.test', password: 'Demo-' + crypto.randomUUID() };
        const { data: user } = await api('/auth/register', {body: credentials, expect: [201]});
        const { data: login } = await api('/auth/login', {body: credentials});
        const token = login.access_token;
        const { data } = await api('/catalog/products', {token});
        state.buyer = {id: user.id, token};
        state.items = data.products;
        $('products').replaceChildren(...state.items.map(product =>
            new Option((product.name || product.title || product.id) + ' · ' + product.price + ' ₽', product.id)));
        $('products').disabled = $('buy').disabled = !state.items.length;
        state.order = null;
        action('cancel').disabled = true;
        $('order').textContent = 'Заказ ещё не создан.';
        $('events').replaceChildren();
        return 'Покупатель ' + credentials.email + ' · товаров ' + state.items.length;
    },
    async health() {
        await api('/health');
        const token = state.admin || state.buyer?.token;
        if (!token) return 'Шлюз доступен. Для проверки сервисов войдите как покупатель или admin.';
        const services = ['auth', 'catalog', 'orders'];
        if (state.admin) services.push('payments', 'notifications', 'analytics');
        const result = await Promise.allSettled(services.map(service => api('/' + service + '/health', {token})));
        return 'Шлюз доступен. Ответили ' + result.filter(item => item.status === 'fulfilled').length + ' из ' + result.length + ' проверенных сервисов.';
    },
    async denied() {
        await api('/catalog/products', {expect: [401]});
        return 'HTTP 401 · каталог требует JWT.';
    },
    async missing() {
        if (!state.buyer) throw new Error('Сначала создайте покупателя.');
        await api('/orders/' + crypto.randomUUID(), {token: state.buyer.token, expect: [404]});
        return 'HTTP 404 · заказ с этим идентификатором отсутствует.';
    },
    async cancel() {
        await api('/orders/' + state.order + '/cancel', {
            token: state.buyer.token, body: {reason: 'Демонстрационная отмена'}
        });
        for (let attempt = 0; attempt < 12; attempt++) {
            await sleep(350);
            const current = await readOrder();
            if (current === 'CANCELLED') {
                action('cancel').disabled = true;
                return 'Событие отмены отражено в проекции.';
            }
        }
        throw new Error('Ожидание проекции отмены истекло.');
    },
    async stats() {
        const {data} = await api('/analytics/summary', {token: state.admin});
        const {data: notes} = await api('/notifications/', {token: state.admin});
        const count = notes.notifications.filter(note => note.orderId === state.order).length;
        return 'Заказов в аналитике: ' + data.total_orders + ' · уведомлений по текущему заказу: ' + count;
    },
    async breaker() {
        const path = '/orders/check-payment/' + (state.order || crypto.randomUUID());
        const results = [];
        for (let i = 0; i < 4; i++) {
            const {data} = await api(path + '?simulate_failure=' + (i < 3), {token: state.admin});
            results.push(data.status);
        }
        $('breaker').textContent = results.join(' → ') + '. Четвёртый вызов без имитации сбоя показывает состояние защиты. Переход OPEN виден в логах Order.';
        return 'Проверка gRPC завершена.';
    }
};

async function readOrder() {
    const path = '/orders/' + state.order;
    const token = state.buyer.token;
    const {status, data} = await api(path, {token, expect: [200, 404]});
    if (status === 404) return null;
    $('order').textContent = data.status + ' · версия ' + data.version + ' · ' + state.order;
    const {data: journal} = await api(path + '/events', {token});
    const events = Array.isArray(journal) ? journal : journal.events;
    $('events').replaceChildren(...events.map(event => {
        const row = document.createElement('li');
        row.textContent = 'v' + event.version + ' · ' + (event.eventType || event.type);
        return row;
    }));
    return data.status;
}

$('checkout').addEventListener('submit', event => {
    event.preventDefault();
    run(async () => {
        const product = state.items.find(item => String(item.id) === $('products').value);
        const quantity = $('quantity').valueAsNumber;
        const {data} = await api('/orders', {token: state.buyer.token, expect: [201],
            body: {userId: state.buyer.id, items: [{productId: String(product.id), quantity}],
                totalAmount: Math.round(product.price * quantity * 100) / 100}});
        state.order = data.orderId;
        action('cancel').disabled = false;
        $('order').textContent = data.status + ' · версия ' + data.version + ' · ' + state.order;
        $('events').replaceChildren();
        for (let attempt = 0; attempt < 24; attempt++) {
            await sleep(450);
            if (await readOrder() === 'CONFIRMED') return 'Оплата подтверждена. События заказа доступны в журнале.';
        }
        return 'Заказ создан. Подтверждение оплаты пока не появилось.';
    });
});
$('admin').addEventListener('submit', event => {
    event.preventDefault();
    run(async () => {
        const password = $('password').value;
        $('password').value = '';
        const {data} = await api('/auth/login', {body: { email: 'admin', password }});
        state.admin = data.access_token;
        action('stats').disabled = action('breaker').disabled = false;
        return 'Панель администратора доступна.';
    });
});
for (const [name, handler] of Object.entries(handlers)) {
    action(name).addEventListener('click', () => run(handler));
}
run(handlers.health);
