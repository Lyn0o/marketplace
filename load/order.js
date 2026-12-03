import http from 'k6/http';
import { check, sleep } from 'k6';

export const options = {
  stages: [
    { duration: '30s', target: 20 },
    { duration: '1m', target: 50 },
    { duration: '30s', target: 0 },
  ],
  thresholds: { checks: ['rate==1'], http_req_failed: ['rate==0'] },
  summaryTrendStats: ['med', 'p(95)', 'p(99)'],
};

const url = 'http://nginx';
const jsonHeaders = { 'Content-Type': 'application/json' };

export function setup() {
  const account = { email: 'load' + Date.now() + '@example.test', password: 'Lab9-demo-password' };
  const response = http.post(url + '/auth/register', JSON.stringify(account), { headers: jsonHeaders });
  if (response.status !== 201) throw Error('Registration ' + response.status);
  return { account, id: response.json('id') };
}

function purchase(data) {
  const login = http.post(url + '/auth/login', JSON.stringify(data.account), { headers: jsonHeaders });
  if (!check(login, { 'login 200': r => r.status === 200 })) return;

  const headers = { ...jsonHeaders, Authorization: 'Bearer ' + login.json('access_token') };
  const catalog = http.get(url + '/catalog/products', { headers });
  if (!check(catalog, { 'catalog 200': r => r.status === 200 && r.json('products').length > 0 })) return;

  const item = catalog.json('products')[0];
  const body = {
    userId: data.id,
    items: [{ productId: String(item.id), quantity: 1 }],
    totalAmount: item.price,
  };
  const order = http.post(url + '/orders', JSON.stringify(body), { headers });
  check(order, { 'order 201': r => r.status === 201 });
}

export default function (data) {
  purchase(data);
  sleep(1);
}
