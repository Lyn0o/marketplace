
"""Build the course report from implementation contracts and measured evidence."""
from pathlib import Path
from zipfile import ZipFile
from io import BytesIO
import json, math, os, re, shutil
from PIL import Image, ImageDraw, ImageFont
from docx import Document
from docx.shared import Cm, Pt, Mm, RGBColor
from docx.enum.text import WD_ALIGN_PARAGRAPH as Align
from docx.enum.style import WD_STYLE_TYPE
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt

ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/'reports/course'
ASSETS=OUT/'figures'; ASSETS.mkdir(exist_ok=True,parents=True)
DEST=ROOT.parent/'Курсовая_Даньков_Ашов_Marketplace.docx'
load=lambda name:json.loads((OUT/name).read_text(encoding='utf8'))
metrics=load('load-results.json')
checks=load('functional.json')
recovery=load('recovery.json')
environment=load('environment.json')
d=Document()
d.core_properties.author='Даньков В.Е., Ашов Н.А.'
d.core_properties.title='Marketplace. Интернет-магазин товаров по подписке'
sec=d.sections[0]
sec.page_width=Mm(210);sec.page_height=Mm(297)
sec.left_margin=Cm(2.5);sec.right_margin=Cm(1.7)
sec.top_margin=Cm(1.8);sec.bottom_margin=Cm(1.8)
sec.different_first_page_header_footer=True
for style in d.styles:
 if style.type in (WD_STYLE_TYPE.PARAGRAPH,WD_STYLE_TYPE.CHARACTER):
  style.font.name='Times New Roman';style.font.color.rgb=RGBColor(0,0,0)
for name,size in [('Normal',14),('Title',18),('Heading 1',17),('Heading 2',15),('Heading 3',14),('Caption',11)]:
 d.styles[name].font.size=Pt(size)
for style in d.styles:
 for border in style.element.xpath('./w:pPr/w:pBdr'):
  border.getparent().remove(border)
d.styles['Normal'].paragraph_format.line_spacing=1.12
d.styles['Normal'].paragraph_format.space_after=Pt(7)
d.styles['Normal'].paragraph_format.widow_control=True
for name in ['Heading 1','Heading 2','Heading 3']:
 d.styles[name].paragraph_format.keep_with_next=True
 d.styles[name].paragraph_format.space_before=Pt(9)
 d.styles[name].paragraph_format.space_after=Pt(9)
footer=sec.footer.paragraphs[0];footer.alignment=Align.CENTER
field=OxmlElement('w:fldSimple');field.set(qn('w:instr'),'PAGE');footer._p.append(field)
figure_number=0
def p(text):
 q=d.add_paragraph(text);q.alignment=Align.JUSTIFY;q.paragraph_format.first_line_indent=Cm(1.25)
 return q
def h(text,level=2,new=False):
 q=d.add_heading(text,level)
 if new:q.paragraph_format.page_break_before=True
 return q
def page(text,level=2):return h(text,level,True)
def center(text,size=14,bold=False,after=10):
 q=d.add_paragraph();q.alignment=Align.CENTER;q.paragraph_format.space_after=Pt(after)
 r=q.add_run(text);r.bold=bold;r.font.size=Pt(size)
 return q
def table(headers,rows,widths=None):
 tab=d.add_table(rows=0,cols=len(headers));tab.style='Table Grid';tab.autofit=False
 if widths:
  for col,w in zip(tab.columns,widths):col.width=Cm(w)
 for i,values in enumerate([headers,*rows]):
  row=tab.add_row();pr=row._tr.get_or_add_trPr();pr.append(OxmlElement('w:cantSplit'))
  if i==0:pr.append(OxmlElement('w:tblHeader'))
  for cell,value in zip(row.cells,values):
   q=cell.paragraphs[0];q.paragraph_format.line_spacing=1.02;q.paragraph_format.space_before=Pt(3);q.paragraph_format.space_after=Pt(3)
   r=q.add_run(str(value));r.font.size=Pt(11);r.bold=i==0
   if i==0:
    shade=OxmlElement('w:shd');shade.set(qn('w:fill'),'E9E9E9');cell._tc.get_or_add_tcPr().append(shade)
 return tab
def figure(path,caption,width=16,height=10.4):
 global figure_number
 im=Image.open(path);width=min(width,height*im.width/im.height)
 q=d.add_paragraph();q.alignment=Align.CENTER;q.paragraph_format.keep_with_next=True
 q.add_run().add_picture(str(path),width=Cm(width))
 figure_number+=1
 q=d.add_paragraph('Рисунок '+str(figure_number)+' — '+caption,'Caption');q.alignment=Align.CENTER
 return figure_number
def code(text):
 q=d.add_paragraph(text);q.paragraph_format.line_spacing=1.0
 for r in q.runs:r.font.size=Pt(11)
def font(size,bold=False):return ImageFont.truetype('C:/Windows/Fonts/'+('timesbd.ttf' if bold else 'times.ttf'),size)
def box(g,x,y,w,height,title,body=''):
 g.rounded_rectangle((x,y,x+w,y+height),radius=10,fill='#eeeeee',outline='black',width=2)
 g.text((x+w/2,y+26),title,font=font(31,True),anchor='mm',fill='black')
 if body:g.multiline_text((x+w/2,y+51),body,font=font(27),anchor='ma',align='center',fill='black',spacing=5)
def arrow(g,points,label='',position=None,dashed=False):
 for (x,y),(xx,yy) in zip(points,points[1:]):
  if dashed:
   length=math.hypot(xx-x,yy-y)
   for n in range(0,int(length),18):
    a=n/length;b=min(n+10,length)/length
    g.line((x+(xx-x)*a,y+(yy-y)*a,x+(xx-x)*b,y+(yy-y)*b),fill='black',width=2)
  else:g.line((x,y,xx,yy),fill='black',width=3)
 x,y=points[-1];xx,yy=points[-2];angle=math.atan2(y-yy,x-xx)
 g.polygon([(x,y),(x-14*math.cos(angle-.45),y-14*math.sin(angle-.45)),(x-14*math.cos(angle+.45),y-14*math.sin(angle+.45))],fill='black')
 if label:
  x,y=position
  rect=g.textbbox((x,y),label,font=font(25),anchor='mm')
  g.rectangle((rect[0]-5,rect[1]-2,rect[2]+5,rect[3]+2),fill='white')
  g.text((x,y),label,font=font(25),anchor='mm',fill='black')
def save(im,key):
 dest=ASSETS/(key+'.png');im.save(dest);return dest
def context():
 im=Image.new('RGB',(1400,560),'white');g=ImageDraw.Draw(im)
 box(g,35,50,335,120,'Покупатель','[Person]\nПодписка и заказы')
 box(g,35,345,335,120,'Администратор','[Person]\nКаталог, доставка, контроль')
 box(g,600,190,420,150,'Marketplace «Ритм»','[Software System]\nРегулярная покупка товаров\nс оплатой и доставкой')
 arrow(g,[(370,110),(470,110),(470,225),(600,225)],'HTTPS/HTTP',(490,87))
 arrow(g,[(370,405),(470,405),(470,300),(600,300)],'Управление',(480,428))
 box(g,1050,390,310,115,'Оператор','[Person]\nМетрики, логи, трассы')
 arrow(g,[(1120,390),(1120,280),(1020,280)])
 return save(im,'c4-context')
def containers():
 im=Image.new('RGB',(1500,1240),'white');g=ImageDraw.Draw(im)
 g.rounded_rectangle((15,15,1485,1220),18,outline='#777777',width=2)
 g.text((40,34),'Граница локального Marketplace / Docker Compose',font=font(29,True),fill='black')
 box(g,70,95,330,105,'Магазин в браузере','[Container: HTML/CSS/JS]')
 box(g,570,95,350,105,'NGINX → Gateway','[Container: NGINX/FastAPI]')
 box(g,1090,95,330,105,'GraphQL Gateway','[Container: Strawberry]')
 arrow(g,[(400,148),(570,148)],'HTTP 8766',(480,123))
 arrow(g,[(920,148),(1090,148)],'GraphQL',(1005,123))
 services=[('Auth','PostgreSQL','8001'),('Catalog × 2','SQLite','8002'),('Subscription','SQLite / Event Store','8008'),('Order','SQLite / Event Store','8003'),('Payment','SQLite / charges','8004 + 50051'),('Delivery','SQLite / deliveries','8009'),('Notification','SQLite / Inbox','8006'),('Analytics','SQLite / projection','8007')]
 for i,(name,db,port) in enumerate(services):
  x=55+(i%4)*365;y=330+(i//4)*265
  box(g,x,y,330,175,name,'[Container: FastAPI]\n'+db+'\nПорт '+port)
  if i<4:arrow(g,[(745,200),(745,275),(x+165,275),(x+165,330)])
  else:arrow(g,[(x+165,555),(x+165,595)])
 g.line([(650,200),(650,230),(30,230),(30,555),(1315,555)],fill='black',width=3)
 g.text((750,530),'REST Gateway → сервисы; внутренние вызовы показаны отдельно',font=font(25),anchor='mm',fill='black')
 box(g,110,880,380,125,'Kafka','[Container: broker]\norders-events, payment-completed')
 box(g,560,880,380,125,'RabbitMQ','[Container: broker]\nsubscription.notifications')
 box(g,1010,880,380,125,'Redis / Consul','[Containers]\nЛимит запросов / health')
 arrow(g,[(1480,420),(1490,420),(1490,805),(300,805),(300,880)],'Order → Kafka',(430,783))
 arrow(g,[(490,940),(520,940),(520,790),(1310,790),(1310,770)])
 arrow(g,[(950,770),(950,840),(750,840),(750,880)],'уведомления',(1010,843))
 box(g,250,1080,1000,100,'Наблюдаемость','Prometheus ← /metrics; Promtail → Loki; OpenTelemetry → Jaeger; Grafana')
 return save(im,'c4-containers')
def sequence(key,actors,steps):
 width=1500;col=(width-100)/len(actors);xs=[50+col*(i+.5) for i in range(len(actors))]
 height=130+len(steps)*67
 im=Image.new('RGB',(width,height),'white');g=ImageDraw.Draw(im)
 for x,a in zip(xs,actors):
  box(g,x-col*.44,10,col*.88,60,a)
  for y in range(75,height-15,15):g.line((x,y,x,y+8),fill='#777777',width=2)
 for i,(a,b,label) in enumerate(steps):
  y=110+i*67
  if a==b:
   g.rectangle((35,y-17,width-35,y+19),fill='#eeeeee',outline='black')
   g.text((width/2,y),label,font=font(28,True),anchor='mm',fill='black')
  else:arrow(g,[(xs[a],y),(xs[b],y)],label,((xs[a]+xs[b])/2,y-18),dashed=label.startswith('200') or label.startswith('503'))
 return save(im,key)
def components(name,domain,repo,adapter):
 im=Image.new('RGB',(1400,430),'white');g=ImageDraw.Draw(im)
 box(g,30,30,365,110,'HTTP Controller','FastAPI / Pydantic\nJWT и права')
 box(g,535,30,350,110,domain,'Прикладные операции')
 box(g,1015,30,355,110,repo,'Собственное хранилище')
 arrow(g,[(395,85),(535,85)],'вызов',(465,65))
 arrow(g,[(885,85),(1015,85)],'транзакция',(950,65))
 box(g,450,255,500,110,adapter,'Входной / выходной адаптер')
 arrow(g,[(710,140),(710,255)],'интеграция',(790,200))
 return save(im,'components-'+name)
def er(name,tables,relationships=[]):
 count=len(tables);width=1500;gap=35;tw=(width-gap*(count+1))/count
 maxrows=max(len(rows) for _,rows in tables)
 height=100+(maxrows+1)*54+95
 im=Image.new('RGB',(width,height),'white');g=ImageDraw.Draw(im)
 for i,(title,rows) in enumerate(tables):
  x=gap+i*(tw+gap);y=25
  for j,txt in enumerate([title,*rows]):
   g.rectangle((x,y,x+tw,y+54),fill='#e8e8e8' if j==0 else 'white',outline='black',width=2)
   g.text((x+12,y+27),txt,font=font(30 if count<3 else 27,j==0),anchor='lm',fill='black')
   y+=54
 links={'Auth':[(0,1,1,4)],'Subscription':[(0,2,1,1),(1,1,2,2)],'Order':[(0,2,1,1)],'Notification':[(0,1,1,1)]}
 for left,lr,right,rr in links.get(name,[]):
  x1=gap+left*(tw+gap)+tw;x2=gap+right*(tw+gap)
  y1=25+lr*54+27;y2=25+rr*54+27;mid=(x1+x2)/2
  arrow(g,[(x1,y1),(mid,y1),(mid,y2),(x2,y2)],dashed=name!='Auth')
 for n,text in enumerate(relationships):
  g.text((width/2,height-65+n*30),text,font=font(27),anchor='mm',fill='black')
 return save(im,'er-'+name)

center('МИНИСТЕРСТВО НАУКИ И ВЫСШЕГО ОБРАЗОВАНИЯ\nРОССИЙСКОЙ ФЕДЕРАЦИИ',12,False)
center('федеральное государственное автономное образовательное\nучреждение высшего образования',12)
center('НАЦИОНАЛЬНЫЙ ИССЛЕДОВАТЕЛЬСКИЙ\nТОМСКИЙ ПОЛИТЕХНИЧЕСКИЙ УНИВЕРСИТЕТ',14,True,23)
center('Инженерная школа информационных технологий и робототехники\nОтделение информационных технологий',13,False,60)
center('КУРСОВАЯ РАБОТА',19,True,14)
center('по дисциплине «Архитектура информационных систем»',14,False,18)
center('Marketplace\nИнтернет-магазин товаров по подписке',18,True,45)
q=d.add_paragraph('Выполнили: Даньков В.Е. и Ашов Н.А.');q.paragraph_format.left_indent=Cm(6)
q=d.add_paragraph('Проверил: Коровкин А.В.');q.paragraph_format.left_indent=Cm(6)
q=center('Томск · 2026',14);q.paragraph_format.space_before=Pt(55)
page('Содержание',1).style=d.styles['Title']
q=d.add_paragraph();field=OxmlElement('w:fldSimple');field.set(qn('w:instr'),'TOC \\o "1-2" \\h \\z');q._p.append(field)

page('1. Введение',1)
h('1.1 Назначение и предметная область')
p('Курсовая работа посвящена проектированию и реализации микросервисного интернет-магазина товаров по подписке Marketplace «Ритм». Покупатель выбирает набор, количество, период поставки и адрес. Система оформляет подписку, создаёт первый заказ и затем повторяет цикл через 7, 14 или 30 дней. Каждый цикл включает учебный платёж, оформление доставки и уведомление в личном кабинете.')
p('Основной домен — регулярная интернет-торговля товарами повседневного спроса. Каталог включает кофе, чай, завтраки, орехи, товары для дома и питомца. Поддомен управления подписками связывает расписание покупателя с обработкой заказа. Идентификация, ассортимент, оплата, доставка, уведомления и аналитика выделены в самостоятельные ограниченные контексты.')
p('Цель проекта — получить проверяемую реализацию распределённого бизнес-процесса. Для этого нужны устойчивое состояние подписки, воспроизводимый заказ каждого периода, компенсация при ошибках, наблюдаемость операций и интерфейс, через который пользователь управляет своим расписанием.')
h('1.2 Задачи и границы реализации')
p('Работа включает восемь бизнес-сервисов, Docker Compose, шлюз, Consul, REST, gRPC, Kafka и RabbitMQ. Event Sourcing применён к подписке и заказу, CQRS — к состоянию заказа и аналитике. Recurring-платёж организован как сохраняемая Saga с компенсацией. Circuit Breaker ограничивает обращения к недоступному платёжному провайдеру.')
p('Оплата моделируется локальным gRPC-провайдером. Доставка оформляется в базе Delivery и завершается действием администратора. Уведомления поступают в локальный кабинет через RabbitMQ. Банковский эквайринг, отправка email и физическая перевозка требуют внешних интеграций за пределами учебного стенда.')

page('1.3 Требования и критерии проверки')
table(['Требование','Реализация','Критерий проверки'],[
('Создание подписки','Catalog + Subscription','Цена взята сервером из каталога, первый цикл создан.'),
('Регулярный заказ','Планировщик и cycles','Наступление nextAt создаёт ровно один цикл очередного номера.'),
('Управление расписанием','PATCH статуса','Пауза блокирует новые периоды, окончательная отмена запрещает возобновление.'),
('Оплата и доставка','Payment + Delivery','Платёж PAID, доставка SCHEDULED, затем DELIVERED.'),
('Компенсация','Durable Saga','При отказе оплаты заказ CANCELLED, при отказе доставки платёж REFUNDED.'),
('Надёжность','Event Store, idempotency, Inbox','Повтор запроса сохраняет результат; перезапуск продолжает цикл.'),
('Безопасность','JWT, RBAC, owner','Запрос без токена 401, чужая подписка 403, неверные поля 422.'),
('Наблюдаемость','Prometheus, Loki, Jaeger','Метрики, журнал переходов Saga и связанные спаны доступны оператору.')])
p('Проверка производительности выполняется отдельно от проверки корректности. Для нагрузочного профиля принят локальный ориентир p95 HTTP менее двух секунд и доля HTTP-ошибок менее одного процента. При стрессовом и пиковом воздействии фиксируется фактическое нарушение порога. Дополнительно проверяется завершение созданных бизнес-циклов.')
h('1.4 Технологии и воспроизводимость')
p('Сервисы написаны на Python и FastAPI. PostgreSQL хранит учётные записи, SQLite — данные остальных контекстов. Контракты описываются Pydantic/OpenAPI и payment.proto. Интерфейс реализован на HTML, CSS и JavaScript с локальным Python-прокси. Все серверные компоненты запускаются Compose из каталога labs-7-9.')

page('2. Архитектура системы',1)
h('2.1 Диаграмма C4 Level 1 — Контекст')
figure(context(),'C4 Level 1. Пользователи и граница Marketplace',height=10)
p('Покупатель просматривает каталог, оформляет подписку и отслеживает заказы. Администратор управляет данными, завершает доставку и запускает проверочные сценарии. Оператор наблюдает здоровье сервисов, задержки и ошибки. Платёжный провайдер реализован учебным компонентом внутри Payment, поэтому в контекстной схеме он входит в границу локальной системы.')
table(['Роль','Доступные действия'],[('Покупатель','Каталог, собственные подписки, собственные доставки и уведомления.'),('Администратор','Общие данные, платежи, аналитика, завершение доставки, имитация отказов.'),('Оператор','Grafana, Prometheus, Loki, Jaeger, Consul, Kafka UI и RabbitMQ Management.')])
p('Внешняя точка входа бизнес-API — NGINX на порту 18080. Магазин доступен на 8766 и передаёт запросы в этот шлюз. Токен передаётся в Authorization. Идентификатор пользователя извлекается сервером из JWT, что исключает подмену владельца подписки в её входном контракте.')

page('2.2 Диаграмма C4 Level 2 — Контейнеры')
figure(containers(),'C4 Level 2. Восемь бизнес-сервисов, хранилища и инфраструктура',height=16)
p('Подписи хранилищ показывают владельцев данных. Каждый сервис использует собственные таблицы и файл БД либо PostgreSQL. В локальном Compose SQLite-файлы размещены на общем томе app-data. Такое размещение упрощает демонстрацию и ограничивает физическую изоляцию данных. Для масштабирования Subscription потребуется координация рабочих процессов; текущий планировщик запускается в одном экземпляре.')

page('2.3 Связь с исходными лабораторными')
source_path=Path(os.environ['TEMP'])/'market-course-sources.json'
if source_path.exists():
 source=list(json.loads(source_path.read_text(encoding='utf8')).values())
 original=Path(source[2]['images'][1])
 target=ASSETS/'lab1-original.png';shutil.copyfile(original,target)
 figure(target,'Исходная архитектура Marketplace из ЛР1',height=8)
p('ЛР1 задала доменную декомпозицию и варианты использования. В ЛР2 были реализованы Auth и Catalog, NGINX, Consul и две реплики каталога. ЛР3 добавила документирование API и GraphQL. В заданиях ЛР4–ЛР5 определены Saga и gRPC-проверка оплаты. ЛР6 сформировала Event Store заказа, Outbox, Kafka и аналитическую проекцию [7–11].')
p('В итоговой версии Subscription добавляет жизненный цикл подписки и планировщик, а Delivery оформляет и завершает доставку. Синхронный координатор Saga сохраняет стадию каждого цикла. Kafka продолжает обновлять проекции заказов и Analytics. RabbitMQ доставляет уведомления из постоянного Outbox. Бизнес-цепочка подписки не запускает параллельную автоматическую оплату прежнего потока OrderCreated.')
table(['Материал','Использование в итоговой работе'],[('ЛР7','JWT, bcrypt, RBAC и ограничение запросов Redis.'),('ЛР8','Три канала наблюдаемости, технический и бизнес-дашборды.'),('ЛР9','Методика сквозного сценария и нагрузки с отказом реплики.'),('Transactional Outbox / Inbox','Повтор доставки, устойчивый ключ и атомарная фиксация результата.')])

page('2.4.1 REST и gRPC-взаимодействие')
figure(sequence('seq-rest',['Браузер','Gateway','Subscription','Catalog'],[(0,1,'POST /subscriptions/ + Bearer JWT'),(1,2,'Проверка JWT и маршрутизация'),(2,3,'GET /products, сервисный JWT'),(3,2,'200: товары и цены'),(2,2,'SubscriptionCreated + CycleScheduled в одной транзакции'),(2,0,'201: подписка через Gateway')]),'Оформление подписки через REST',height=7)
p('Subscription вычисляет сумму по цене каталога и количеству. Пользователь выбирает только продукт, количество, интервал и адрес. Сумма и владелец назначаются сервером. В SQLite фиксируются событие создания, текущая проекция и первая строка cycles.')
figure(sequence('seq-grpc',['Subscription','Payment','gRPC-провайдер'],[(0,1,'POST /charges, ключ orderId'),(1,2,'CheckPaymentStatus, timeout = 2 с'),(2,1,'gRPC OK / SUCCESS либо UNAVAILABLE'),(1,1,'Circuit Breaker: 3 ошибки → OPEN, reset = 10 с'),(1,0,'PAID / DECLINED либо HTTP 503')]),'gRPC внутри операции recurring-платежа',height=6)
p('Внутренний RPC принимает order_id, amount и simulate_failure. Payment хранит результат списания по orderId. Повторный ключ с той же суммой возвращает сохранённый результат, а изменение суммы даёт 409.')

page('2.4.2 Асинхронные потоки Kafka и RabbitMQ')
figure(sequence('seq-brokers',['Order','Kafka','Analytics','Notification','RabbitMQ'],[(0,1,'orders-events: OrderCreated'),(1,2,'Обновить количество и состояние'),(0,1,'orders-events: OrderPaid / OrderCancelled'),(1,2,'Обновить сумму и статус'),(3,3,'HTTP-команда Saga → messages.status = QUEUED'),(3,4,'Persistent message, message_id'),(4,3,'Доставка subscription.notifications'),(3,3,'messages = SENT + Inbox в одной транзакции'),(3,4,'ACK после commit')]),'События заказов и доставка уведомлений',height=10)
p('Kafka применяется как журнал для независимых проекций. Ключ orderId сохраняет принадлежность событий одному агрегату. Consumer group аналитики и группа модели чтения имеют собственные позиции. Поток payment-completed сохранён для прежних одиночных заказов. Подписочный заказ оплачивается только координатором Saga.')
p('RabbitMQ используется как очередь доставки сообщений кабинета. Notification публикует строки QUEUED с persistent delivery mode и publisher confirms. Потребитель атомарно фиксирует SENT и запись inbox. До этого подтверждение доставки не отправляется. Повторный message_id обнаруживается по первичному ключу Inbox.')

page('2.5 Saga регулярного заказа')
figure(sequence('seq-saga',['Subscription','Order','Payment','Delivery','Notification'],[(0,1,'Создать заказ с recurringOrderId'),(0,2,'Списать по orderId'),(0,1,'Подтвердить оплату'),(0,3,'Оформить доставку'),(0,4,'Поставить уведомление в Outbox'),(0,0,'COMPLETED: сохранить следующий срок'),(0,0,'При отказе оплаты или доставки'),(0,2,'Идемпотентный refund, если есть платёж'),(0,1,'Отменить заказ'),(0,4,'Уведомить о компенсации'),(0,0,'COMPENSATED; подписка PAST_DUE')]),'Оркестрируемая Saga и компенсация',height=11)
p('Состояния NEW, ORDER_CREATED, CHARGED, ORDER_PAID, DELIVERY_BOOKED, COMPLETED и стадии компенсации хранятся в cycles. После перезапуска рабочий процесс читает незавершённые строки. Каждый внешний шаг повторяется с прежним идентификатором заказа. Этап CHARGED подтверждает сохранённое списание, а COMPENSATING продолжает возврат и отмену до получения результатов.')
p('При временной ошибке увеличивается attempts и назначается retry_at. Четыре безуспешные попытки на этапе оплаты переводят цикл к компенсации. Ошибки самой компенсации остаются повторяемыми, чтобы восстановление зависимого сервиса позволило завершить процесс.')

services=[
dict(name='Auth',prefix='auth',module='auth_service/main.py',domain='Authentication',repo='PostgreSQL',adapter='JWT / bcrypt',
purpose='Auth регистрирует учётные записи, проверяет пароль и выдаёт JWT. Публичная регистрация создаёт роль user. Вход admin использует заданный при запуске пароль. Auth предоставляет субъект и роль для остальных сервисов.',
tables=[('roles',['name TEXT PK']),('users',['id TEXT PK','email TEXT UNIQUE','password_hash TEXT','role TEXT FK'])],
relations=['roles.name (1) → users.role (N), настоящий внешний ключ PostgreSQL'],
data='Пользователь имеет уникальный email и связь с допустимой ролью. Пароль хранится как bcrypt-хеш. JWT содержит sub, role, iat, exp, iss и aud; срок действия 30 минут. Удаление пользователей и refresh-токены в текущем API отсутствуют.',
methods=[('POST','/register','Публично','Email, пароль → id и роль user; 201, 409, 422.'),('POST','/login','Публично','Учётные данные → access_token; 200 или 401.'),('GET','/me','JWT','Субъект и роль текущего пользователя.')],
rules='Регистрация роли admin отклоняется. Проверка длины учитывает ограничение bcrypt по байтам. Gateway проверяет JWT до доступа к закрытым маршрутам, сервисы повторяют контроль владельца ресурса.'),
dict(name='Catalog',prefix='catalog',module='catalog_service/main.py',domain='Product CRUD',repo='SQLite products',adapter='REST / две реплики',
purpose='Catalog владеет ассортиментом и ценами. Общий каталог доступен авторизованным клиентам, витрина /store публично показывает товары подписки. Два экземпляра используют одинаковый образ и общий файл каталога.',
tables=[('products',['id INTEGER PK','name TEXT','price REAL'])],relations=['Catalog имеет одну физическую таблицу; productId в подписке — межсервисная ссылка'],
data='Карточка товара содержит идентификатор, название и цену. Учебные наборы используют id 101–106. Subscription получает каталог через REST и сохраняет снимок названия и суммы на момент оформления. Изменение цены товара не изменяет ранее созданную подписку.',
methods=[('GET','/store','Публично','Публичная витрина товаров подписки.'),('GET','/products','JWT','Полный список товаров.'),('POST','/products','admin','Создать карточку, ответ 201.'),('PUT','/products/{product_id}','admin','Изменить название и цену.'),('DELETE','/products/{product_id}','admin','Удалить товар, ответ 200/404.')],
rules='Pydantic ограничивает длину названия и требует положительную конечную цену. Отсутствующий товар при создании подписки приводит к 404. Общий файл SQLite остаётся общей точкой отказа двух реплик.'),
dict(name='Subscription',prefix='subscriptions',module='subscription_service/main.py, store.py',domain='Scheduler / Saga',repo='Event Store + cycles',adapter='REST service_client',
purpose='Subscription владеет расписанием и журналом подписки, создаёт регулярные циклы и координирует Saga. Планировщик каждые 0,5 секунды выбирает активные подписки с наступившим nextAt и обрабатывает до 20 готовых циклов за проход.',
tables=[('events',['seq INTEGER PK','subscription_id TEXT','version INTEGER','kind TEXT','payload TEXT (JSON)','created REAL','UNIQUE(id, version)*']),('subscriptions',['id TEXT PK','body TEXT (JSON)']),('cycles',['id TEXT PK','subscription_id TEXT','cycle_number INTEGER','stage TEXT','attempts INTEGER','retry_at REAL','error TEXT','body TEXT (JSON)','UNIQUE(id, cycle)*'])],
relations=['* UNIQUE(subscription_id, version) и UNIQUE(subscription_id, cycle_number)', 'subscriptions.id (1) — events.subscription_id (N) / cycles.subscription_id (N), логические связи'],
data='events является источником состояния подписки. payload содержит изменения доменных полей. subscriptions хранит текущую проекцию для чтения. cycles хранит состояние выполняемого процесса, снимок суммы и адреса, ключ заказа, число попыток и дату повторной обработки. Снимок исключает изменение заказа при последующей правке состояния подписки.',
methods=[('POST','/','JWT','Оформить подписку и первый цикл, 201.'),('GET','/','JWT','Список собственных подписок, admin видит все.'),('GET','/{sid}','Владелец','Состояние, журнал и циклы.'),('PATCH','/{sid}','Владелец','ACTIVE, PAUSED или CANCELLED.'),('POST','/{sid}/renew','Владелец','Досрочный заказ активной подписки.'),('POST','/{sid}/demo-cycle','admin','Успех, отказ оплаты, сбой провайдера/доставки.'),('POST','/admin/rebuild','admin','Восстановить проекцию из events.')],
rules='Новый цикл получает детерминированный UUID от id подписки и номера периода. UNIQUE и BEGIN IMMEDIATE защищают номер цикла. Пока предыдущий цикл открыт, новая команда получает 409. Пауза влияет на будущие периоды; уже начатая Saga завершается. Отменённая подписка имеет конечный статус.'),
dict(name='Order',prefix='orders',module='order_service/commands.py, queries.py, store.py',domain='Commands / Queries',repo='Events + read model',adapter='Kafka Outbox',
purpose='Order хранит историю заказа, проверяет допустимость команд и строит модель чтения. Для подписки координатор передаёт recurringOrderId и subscriptionId. Эти поля доступны сервисному административному запросу.',
tables=[('events',['seq INTEGER PK','event_id TEXT UNIQUE','order_id TEXT','version INTEGER','body TEXT (JSON)','UNIQUE(order_id, version)']),('outbox',['event_id TEXT PK','kafka_sent INTEGER','rabbit_sent INTEGER']),('orders_view',['order_id TEXT PK','body TEXT (JSON)'])],
relations=['events.event_id (1) — outbox.event_id (1), логическая связь', 'Поток events.order_id (N) → orders_view.order_id (1), проекция'],
data='OrderCreated хранит товары, userId, totalAmount и данные подписки. OrderPaid хранит paidAmount и paymentMethod. OrderCancelled хранит причину. Поле version фиксирует порядок. Read model может временно отставать от ответа команды. Outbox фиксируется одновременно с событием и публикуется в Kafka с повторной попыткой.',
methods=[('POST','/','JWT / service','Создать заказ, для recurring повтор идемпотентен.'),('GET','/','JWT','Собственные заказы.'),('GET','/{order_id}','Владелец','Состояние read model.'),('GET','/{order_id}/events','Владелец','История событий.'),('POST','/{order_id}/pay','Владелец / Saga','Подтверждение оплаты.'),('POST','/{order_id}/cancel','Владелец / Saga','Отмена заказа.'),('POST','/admin/rebuild','admin','Восстановить read model.'),('GET','/check-payment/{order_id}','admin','Учебная gRPC-проверка оплаты.')],
rules='Для recurring-заказов прямые команды pay и cancel покупателя запрещены. Повтор подтверждения и повтор отмены координатором возвращают существующее состояние. UNIQUE(order_id, version) обнаруживает конфликт команд. В историческом API одиночного заказа сумма принимается от клиента; магазин подписок использует серверный расчёт Catalog → Subscription.'),
dict(name='Payment',prefix='payments',module='payment_service/main.py, recurring.py',domain='Charge / Refund',repo='SQLite charges',adapter='gRPC / Circuit Breaker',
purpose='Payment сохраняет учебные списания и возвраты по ключу заказа. Обращение к локальному gRPC-провайдеру защищено Circuit Breaker. Контракт различает отрицательный бизнес-ответ DECLINED и транспортную недоступность 503.',
tables=[('charges',['order_id TEXT PK','amount REAL NOT NULL','status TEXT NOT NULL','transaction_id TEXT'])],relations=['order_id — уникальный ключ идемпотентности и межсервисная ссылка на Order'],
data='Статусы charges равны PAID, DECLINED или REFUNDED. Повторный orderId с другой суммой даёт 409. Refund переводит PAID в REFUNDED и повторяется без второго возврата. Ошибка провайдера не создаёт завершённый платёж, поэтому координатор повторяет тот же ключ после восстановления.',
methods=[('POST','/charges','admin / service','amount, orderId, mode → результат или 503.'),('GET','/charges','admin','До 200 последних платежей.'),('POST','/charges/{order_id}/refund','admin / service','Идемпотентный возврат, 200/404.'),('GET','/breaker','admin','closed/open/half-open, счётчик ошибок.'),('RPC','CheckPaymentStatus','Внутренняя сеть','PaymentRequest → PaymentResponse, timeout 2 с.')],
rules='Порог размыкания равен трём ошибкам, время до пробного вызова — 10 секунд. Проверочные режимы доступны только admin. Для реального эквайринга требуется передавать idempotency key самому провайдеру и восстанавливать неопределённый результат списания. Учебный провайдер возвращает результат без внешнего движения средств.'),
dict(name='Delivery',prefix='delivery',module='delivery_service/main.py',domain='Booking / Completion',repo='SQLite deliveries',adapter='Notification REST',
purpose='Delivery оформляет доставку по оплаченному заказу и показывает её владельцу. Создание идемпотентно по orderId. Ввод адреса и контекст пользователя приходят от координатора. Администратор завершает учебное вручение.',
tables=[('deliveries',['order_id TEXT PK','user_id TEXT NOT NULL','address TEXT NOT NULL','status TEXT NOT NULL','created REAL NOT NULL'])],relations=['user_id и order_id — логические ссылки на Auth и Order; межсервисных FK нет'],
data='Стадия SCHEDULED означает оформленную доставку. DELIVERED устанавливается после административного подтверждения. Повтор бронирования с тем же заказом и адресом возвращает сохранённую строку. Изменение владельца или адреса под существующим ключом возвращает 409.',
methods=[('POST','/','admin / service','Бронирование, 200 либо 409 при отказе.'),('GET','/','JWT','Доставки владельца, все записи для admin.'),('POST','/{order_id}/complete','admin','Уведомление о вручении и статус DELIVERED.')],
rules='Имитация адреса вне зоны обслуживания используется для компенсационного сценария. После отказа Payment выполняет refund, Order отменяется. Подтверждение вручения сначала сохраняет идемпотентное уведомление в Notification, затем фиксирует DELIVERED. Повтор команды завершает действие после временного сбоя.'),
dict(name='Notification',prefix='notifications',module='notification_service/main.py, durable.py',domain='Outbox / Inbox',repo='SQLite messages',adapter='RabbitMQ queue',
purpose='Notification принимает сообщения Saga, сохраняет их и доставляет в личный кабинет через RabbitMQ. Исходящее сообщение и результат обработки сохраняются в SQLite. У пользователя доступна только собственная выдача /messages.',
tables=[('messages',['id TEXT PK','user_id TEXT','order_id TEXT','event TEXT','message TEXT','status TEXT','created REAL']),('inbox',['message_id TEXT PK','processed REAL'])],
relations=['messages.id (1) — inbox.message_id (0..1), логическая связь по ключу доставки'],
data='Ключи уведомлений имеют вид orderId:ready, orderId:failed и orderId:delivered. Для одного бизнес-действия повтор HTTP-команды не создаёт новую строку. QUEUED означает ожидание публикации или завершения доставки. SENT и запись Inbox фиксируются вместе перед ACK.',
methods=[('POST','/messages','admin / service','Поставить сообщение в постоянный Outbox.'),('GET','/messages','Владелец','До 200 последних собственных сообщений.'),('GET','/','admin','Исторические уведомления прежнего контура.')],
rules='Publisher confirms подтверждают приём брокером. Потребитель использует prefetch_count=20 и атомарную запись Inbox. Если сообщение придёт снова, бизнес-эффект пропускается. Уведомление отображается в кабинете; интеграция с почтовым провайдером может быть добавлена в отдельный адаптер.'),
dict(name='Analytics',prefix='analytics',module='analytics_service/projection.py, main.py',domain='Event Projection',repo='SQLite analytics',adapter='Kafka consumer group',
purpose='Analytics получает события заказа и обновляет независимые агрегаты. Чтение сводки не вызывает бизнес-сервисы. Сервис позволяет проверить число заказов, распределение по статусам, средний чек и накопленную сумму зарегистрированных оплат.',
tables=[('processed',['event_id TEXT PK']),('analytics_orders',['order_id TEXT PK','amount REAL NOT NULL','paid_amount REAL NOT NULL','status TEXT NOT NULL','version INTEGER NOT NULL'])],
relations=['processed хранит ключи дедупликации событий; analytics_orders хранит последнее состояние заказа'],
data='Для OrderCreated создаётся аналитическая строка. OrderPaid записывает paid_amount, OrderCancelled меняет статус. Обновление проекции и processed выполняется в одной транзакции. Версии контролируют последовательность и выявляют пропущенное событие.',
methods=[('GET','/summary','admin','total_orders, paid_amount, status_counts, average_order_amount.')],
rules='paid_amount отражает историческую сумму оплат. Возвраты доступны в charges Payment. Отчёт о чистой выручке потребовал бы отдельного события возврата и отдельной аналитической меры. Статистика может запаздывать на время доставки Kafka, поэтому e2e проверяет её с ожиданием.')
]

page('3. Детальное описание микросервисов',1)
p('Восемь сервисов разделяют ответственность по бизнес-контекстам. Gateway и GraphQL являются инфраструктурными адаптерами. Для каждого бизнес-сервиса ниже приведены компоненты, таблица методов и физическая реляционная схема собственного хранилища. Методы health, metrics, docs и openapi.json являются общими служебными интерфейсами.')
table(['Сервис','Порт','Хранилище','Основная ответственность'],[(s['name'],str(port),db,role) for s,port,db,role in zip(services,[8001,8002,8008,8003,8004,8009,8006,8007],['PostgreSQL','SQLite','SQLite','SQLite','SQLite','SQLite','SQLite','SQLite'],['Учётные записи','Ассортимент','Подписка и Saga','Заказы и события','Списание и возврат','Доставка','Сообщения кабинета','Проекция заказов'])])
p('Связи между контекстами передаются идентификаторами и контрактами. Внешний ключ PostgreSQL существует внутри Auth. Для SQLite-таблиц диаграммы явно обозначают логические связи, которые поддерживаются кодом. Схемы сверены с sqlite_master работающих контейнеров и сохранены в reports/course/database-schemas.json.')
p('Сохранение событий и проекций в одном SQLite-файле даёт локальную транзакционность. Отдельные сервисы согласуются через Saga и доставку событий. Общий том Compose удобен для учебного запуска, но создаёт общую зависимость от диска и хоста.')

for i,s in enumerate(services,1):
 page(f"3.{i} {s['name']} — компоненты и API")
 p(s['purpose'])
 figure(components(s['name'],s['domain'],s['repo'],s['adapter']),f"Архитектура компонентов {s['name']}",height=6)
 p('Реализация расположена в '+s['module']+'. Внешний префикс маршрутов — /'+s['prefix']+'.')
 methods=[tuple(str(v).replace('/charges/{order_id}/refund','/charges/{order_id}/\nrefund') for v in row) for row in s['methods']]
 table(['Метод','Путь внутри сервиса','Доступ','Назначение'],methods,[1.9,4.4,2.4,8.1])
 page(f"3.{i}.1 {s['name']} — реляционная модель")
 figure(er(s['name'],s['tables'],s['relations']),f"Физическая схема данных {s['name']}",height=10)
 p(s['data'])
 h('Правила целостности и обработки',3)
 p(s['rules'])
 if s['name']=='Subscription':
  table(['Событие','Изменение'],[('SubscriptionCreated','userId, productId, quantity, intervalDays, address, amount, status, nextAt.'),('CycleScheduled','cycleNumber и lastOrderId.'),('CycleCompleted','lastResult и новый nextAt.'),('CycleCompensated','lastResult=COMPENSATED и PAST_DUE.'),('SubscriptionStatusChanged','ACTIVE, PAUSED либо CANCELLED.')])
 if s['name']=='Order':
  p('Поле rabbit_sent сохранено для совместимости ранних лабораторных. Текущий публикатор помечает этот маршрут пропущенным, а активный Outbox заказа направлен в Kafka. JSON body содержит снимки команд и контекст трассировки.')

page('4. Контракты и документирование API',1)
counts=[]
for s in services:
 api=load('openapi-'+s['prefix']+'.json')
 ops=[(method.upper(),path) for path,obj in api['paths'].items() for method in obj if method in ('get','post','patch','put','delete') and path not in ('/health','/metrics')]
 counts.append((s['name'],len(ops),'/'+s['prefix']+'/docs'))
table(['Сервис','Бизнес-операций REST','Swagger UI на порту 18080'],counts)
p('Суммарно бизнес-сервисы предоставляют '+str(sum(r[1] for r in counts))+' REST-операций. Служебные health и metrics исключены из подсчёта. Дополнительно доступен один gRPC-метод и прежний GraphQL-интерфейс заказов. Снимки актуальных OpenAPI-контрактов сохранены рядом с результатами тестов.')
h('4.1 Полный пример оформления')
code('POST /subscriptions/\nAuthorization: Bearer <JWT покупателя>\nContent-Type: application/json\n\n{"productId":101,"quantity":1,"intervalDays":30,\n "address":"Томск, улица Пушкина, дом 10"}')
p('Ответ 201 содержит id подписки, userId из токена, productName, рассчитанный amount, статус ACTIVE, nextAt, cycleNumber и lastOrderId. Проверяемый пример из e2e использует набор кофе стоимостью 1490 рублей. Клиент затем опрашивает GET /subscriptions/{sid}, чтобы увидеть переходы Saga и события.')

page('4.2 Ошибки, повторные команды и контракты брокеров')
table(['Ситуация','Код','Действие клиента'],[('JWT отсутствует или истёк','401','Повторный вход.'),('Чужая подписка или команда admin','403','Прекратить действие с данным ресурсом.'),('Отсутствующий товар/объект','404','Обновить выбор или идентификатор.'),('Открытый цикл / конфликт ключа','409','Получить существующий цикл, проверить параметры.'),('Неверные поля тела','422','Исправить значения.'),('Лимит запросов','429','Повторить после Retry-After.'),('Провайдер недоступен','503','Saga повторяет попытку с тем же orderId.')])
table(['Транспорт','Контракт','Гарантия на уровне приложения'],[('Kafka orders-events','eventId, orderId, version, eventType, timestamp, payload, context','Outbox, порядок версий, processed/eventId.'),('Kafka payment-completed','eventType, orderId, amount, context','Сохранённый поток прежних одиночных заказов.'),('Rabbit subscription.notifications','id, user_id, order_id, event, message, status, created','Outbox messages и Inbox по id.'),('gRPC PaymentRequest','order_id, amount, simulate_failure','Дедлайн 2 с, Circuit Breaker в Payment.')])
p('Координатор использует короткоживущий сервисный JWT со сроком 60 секунд и ролью admin для внутренних вызовов. В учебной сборке секрет общий. Для развёртывания за пределами локального стенда потребуется выделенная сервисная идентичность с ограниченными scopes и защищённый транспорт.')

page('5. Паттерны и надёжность',1)
h('5.1 Event Sourcing и CQRS')
p('Состояние подписки восстанавливается последовательным применением payload из events. Команда rebuild очищает только производную таблицу subscriptions и создаёт её заново. Cycles сохраняет выполнение текущей Saga и не удаляется. Проверка до и после rebuild сравнивает состояние, журнал и циклы целиком.')
p('У заказа команды и запросы разделены по модулям. Команда записывает событие, потребитель Kafka обновляет orders_view, а чтение обращается к этой проекции. Аналитика ведёт отдельную модель со своей группой потребителей. Это даёт разные модели записи и чтения и явное окно eventual consistency [1, гл. 6–7].')
h('5.2 Outbox, Inbox и идемпотентность')
p('Order атомарно сохраняет событие и outbox. В Notification сама строка messages со статусом QUEUED выполняет роль Outbox. Подтверждение брокера и локальная отметка не образуют общую транзакцию, поэтому дубли возможны. Inbox в Notification и processed в Analytics сохраняют ключ доставки вместе с результатом обработки.')
table(['Операция','Ключ повторного выполнения'],[('Период подписки','UNIQUE(subscription_id, cycle_number).'),('Заказ периода','Детерминированный UUID recurringOrderId.'),('Списание / возврат','charges.order_id и сохранённый статус.'),('Доставка','deliveries.order_id.'),('Уведомление','orderId + суффикс ready/failed/delivered.'),('Проекция аналитики','processed.event_id и version заказа.')])

page('5.3 Сбои и компенсационные переходы')
table(['Момент сбоя','Сохранённое состояние','Поведение при восстановлении'],[
('После создания заказа до отметки стадии','OrderCreated уже существует, cycles ещё NEW.','Повтор с recurringOrderId возвращает заказ.'),
('После списания до отметки CHARGED','charges имеет PAID.','Повтор /charges возвращает тот же transactionId.'),
('После бронирования доставки','deliveries имеет order_id.','Повтор /delivery/ возвращает ту же запись.'),
('После возврата до отмены заказа','charges имеет REFUNDED.','Повтор refund безопасен, затем cancel.'),
('После публикации до обработки уведомления','messages остаётся QUEUED.','Повторная публикация подавляется Inbox.'),
('После commit потребителя до ACK','SENT и Inbox уже сохранены.','Повторная доставка подтверждается без второго эффекта.')])
p('Координатор переводит отказавший цикл в COMPENSATING, выполняет refund при существовании платежа, отменяет заказ и уведомляет пользователя. Компенсация имеет собственные повторные попытки. Переход подписки в PAST_DUE останавливает автоматические будущие периоды до решения пользователя.')
p('При отказе после оформленной доставки, например при недоступном Notification, цикл повторяет отправку уведомления. Отмена уже оформленной перевозки не входит в текущие команды Delivery. Поэтому окончательная компенсация предусмотрена до успешного бронирования; временные сбои последующих шагов восстанавливаются повтором.')
p('Историческая хореография RabbitMQ из ЛР4 была основана на OrderCreated, PaymentCompleted, PaymentFailed и OrderCancelled. В проекте подписок выбран сохраняемый координатор, поскольку он должен управлять номером периода, сроком следующего заказа и последовательностью возврата. Унаследованные обработчики AMQP доступны для учебного сравнения [10].')

page('5.4 Circuit Breaker, Gateway и Service Discovery')
p('Circuit Breaker Payment реагирует на транспортные ошибки gRPC. Три ошибки открывают цепь. При открытой цепи вызов блокируется локально и возвращается 503. Через 10 секунд допускается пробный вызов. Успех возвращает closed. Бизнес-отказ DECLINED хранится в charges и инициирует компенсацию без накопления транспортных ошибок.')
p('NGINX проксирует запросы в Gateway. Docker resolver с TTL 5 секунд позволяет обновлять адрес шлюза после пересоздания контейнера. Gateway применяет Redis-счётчик фиксированного окна, проверяет JWT и роль, затем вызывает сервис. В текущем нагрузочном прогоне использован RATE_LIMIT=20000 запросов на окно, чтобы измерять приложение без раннего ограничения трафика.')
p('Consul хранит регистрацию и HTTP health checks всех сервисов. Маршрутизация Catalog использует Docker DNS-имя catalog-replicas. Оба экземпляра каталога имеют общие данные и независимые процессы. Проверка здоровья, балансировка запросов и резервирование данных являются разными уровнями системы.')
table(['Средство','Область действия'],[('NGINX / Gateway','Единая точка входа, маршрутизация и контроль доступа.'),('Redis','Атомарный счётчик лимита и TTL окна.'),('Consul','Реестр и периодические HTTP-проверки.'),('Docker DNS','Разрешение адресов сервисов и реплик.'),('Circuit Breaker','Защита Payment от повторных ошибок провайдера.')])

page('6. Фронтенд интернет-магазина',1)
figure(OUT/'store-desktop.png','Главная страница магазина «Ритм»',height=14)
p('Витрина показывает шесть наборов, цену, поиск и оформление подписки. Форма запрашивает количество, период и адрес. Пользователь проходит регистрацию или вход, затем получает личный кабинет. Сервер вычисляет цену по каталогу; браузер показывает предварительную сумму. Токен хранится в памяти страницы.')
p('Интерфейс адаптируется к экрану 390 пикселей. Поля имеют подписи, интерактивные элементы доступны с клавиатуры, статусы выводятся через aria-live. Ошибки API отображаются рядом с формой либо в уведомлении. Переходы по подписке видны в истории без ручного обновления благодаря периодическому опросу.')

page('6.1 Личный кабинет и контроль заказа')
figure(OUT/'store-subscription.png','Подписка, завершённый цикл и журнал событий',height=11)
p('Кабинет показывает сумму, период, адрес, следующую дату и текущий статус. Покупатель может поставить подписку на паузу, возобновить её, окончательно отменить либо создать следующий заказ раньше. История содержит цикл, его стадию и упорядоченные события с версиями.')
p('В разделе доставки покупатель видит собственные заказы SCHEDULED или DELIVERED. В уведомлениях отображаются результаты Saga и вручения. Администратор может завершить доставку и проверить, что повтор команды не создаёт второе уведомление.')

page('6.2 Административная панель и сценарий защиты')
figure(OUT/'store-admin.png','Панель сценариев отказа и реестр Payment',height=10)
table(['Действие','Что показать на защите'],[('Оформить подписку','Цикл NEW → COMPLETED, заказ, платёж и доставка.'),('Заказать раньше','Второй номер цикла и другой детерминированный orderId.'),('Отказ оплаты','DECLINED, CANCELLED и PAST_DUE.'),('Отказ доставки','PAID → REFUNDED, отменённый заказ.'),('Недоступность провайдера','Попытки, Circuit Breaker и компенсация.'),('Завершить доставку','DELIVERED и одно DeliveryCompleted уведомление.')])
p('Панель содержит ссылки на Grafana, Jaeger, Kafka UI, RabbitMQ Management и сохранённый HTTP-стенд. Вход администратора выполняется с паролем из локального .env. Текст отчёта и результаты тестов не содержат этот пароль.')

page('7. Наблюдаемость и аналитика',1)
if source_path.exists():
 original=Path(source[8]['images'][0]);target=ASSETS/'lab8-observability.png';shutil.copyfile(original,target)
 figure(target,'Исходная схема наблюдаемости ЛР8',height=7)
p('В итоговой сборке Prometheus опрашивает 11 экспортёров, включая Subscription и Delivery. Интервал scrape равен 5 секундам. Технический дашборд показывает запросы, задержки, ошибки и ресурсы. Бизнес-дашборд отражает создание заказов, оплаты и отмены. Analytics API дополняет их состоянием событийной проекции.')
table(['Инструмент','Назначение и проверка'],[('Prometheus','/metrics, Targets, частота запросов и гистограмма задержек.'),('Promtail / Loki','JSON-логи контейнеров и поиск по service_name/level.'),('OpenTelemetry / Jaeger','Контекст REST и шагов Saga, спаны recurring_saga.'),('Grafana','Технический и бизнес-дашборды, Explore.'),('Kafka UI','События заказа, группы и offsets.'),('RabbitMQ Management','Очередь уведомлений, Ready и Unacked.')])
p('При планировании цикла Subscription сохраняет trace context в его снимке. После перезапуска он извлекается перед recurring_saga, а service_client передаёт контекст в HTTP-зависимости. Цикл можно сопоставить с журналом по orderId. JSON-логи содержат stage и attempts.')

page('7.1 Метрики, логи и трассировка')
if source_path.exists():
 target=ASSETS/'lab8-technical.png';shutil.copyfile(Path(source[8]['images'][3]),target)
 figure(target,'Технический дашборд из ЛР8 как основа текущей диагностики',height=8)
code('sum by(job) (rate(http_requests_total[1m]))\n{service_name="subscription"} | json | level="error"')
p('Первый запрос показывает интенсивность HTTP по экспортёрам. Второй выделяет ошибки координатора в Loki. Рост p95 вместе с низкой частотой ошибок означает замедление ответов. Статус успешного HTTP-запроса ещё не устанавливает завершение асинхронной обработки, поэтому в тесте отдельно ожидается терминальная стадия каждого созданного цикла.')
p('Во время анализа возврата следует сопоставить cycles.stage, charges.status и состояние заказа. Analytics.paid_amount остаётся накопленной суммой оплат. В исследовании компенсации используется реестр Payment, где возврат имеет явный статус REFUNDED.')

page('8. Проверки и результаты',1)
h('8.1 Среда и методика')
p('Испытания выполнены 5 декабря 2026 года на локальном Docker Desktop. Docker Engine '+str(environment['ServerVersion'])+' предоставлял '+str(environment['NCPU'])+' CPU и '+str(round(environment['MemTotal']/1024**3,2))+' ГиБ памяти. Приложения, брокеры и наблюдаемость работали на одном хосте. Это измерение учебного стенда, без экстраполяции на промышленный кластер.')
p('Функциональный скрипт check_subscription.py проходит публичный Gateway. Нагрузочный скрипт load_subscription.py использует httpx, модель закрытого цикла и паузу 50 мс между запросами виртуального пользователя. JWT оформляется до измерения. Прогон включает чтение каталога, подписок и доставок, а также до 20 созданий подписки в каждом профиле.')
table(['Профиль','Параллелизм и длительность','Назначение'],[
('Нагрузочный','5 пользователей, 20 с','Базовая работа под устойчивым запросным потоком.'),
('Стрессовый','10 → 40 → 100, по 10 с','Рост задержек при ступенчатом увеличении нагрузки.'),
('Пиковый','2 на 8 с → 120 на 10 с → 2 на 12 с','Кратковременный скачок и восстановление.'),
('Короткий длительный','8 пользователей, 45 с','Стабильность на продолжительном для стенда интервале.')])
p('После HTTP-фазы тест ожидает все созданные циклы до COMPLETED либо COMPENSATED и ставит тестовые подписки на паузу. Измерение p95 относится ко всему профилю. Число запросов зависит от времени ответа, поэтому более медленная система получает меньше запросов в модели закрытого цикла. Короткий длительный профиль не устанавливает отсутствие утечек на многочасовой работе.')

page('8.2 Функциональные и негативные проверки')
russian=['Аутентификация и валидация','Изоляция владельца и доступ admin','Подписка → доставка → RabbitMQ','Идемпотентное списание','Второй регулярный заказ','Пауза и восстановление из событий','Отказ оплаты и компенсация','Отказ доставки и возврат','Circuit Breaker открыт','Восстановление Circuit Breaker','Повторы при недоступном провайдере','Окончательная отмена']
table(['Проверка','Результат'],[(name,'Пройдена') for name in russian])
first=checks['checks'][2]['result']
p('Первый проверочный цикл оформил подписку '+first['subscriptionId']+' и заказ '+first['orderId']+'. Ожидание терминального состояния после создания заняло '+str(first['seconds'])+' с. Проверены доставка, сообщение SENT, повтор платежа с тем же transactionId и отсутствие повторного эффекта.')
p('При отказе доставки платёж стал REFUNDED, заказ — CANCELLED, подписка — PAST_DUE. При недоступности gRPC-провайдера открылась цепь, после паузы пробный успешный вызов вернул closed. Все проверки используют фактические ответы API и сохраняют идентификаторы в functional.json.')
p('Существующие девять тестов Order/CQRS завершились успешно. Браузерная проверка прошла регистрацию, выбор набора, оформление, историю событий, паузу, доставку и уведомление. На ширине 390 пикселей горизонтальное переполнение отсутствовало. Дополнительно проверены администратор и повторное завершение доставки с одним уведомлением.')

page('8.3 Измеренные нагрузочные результаты')
rows=[]
names={'load':'Нагрузка','stress':'Стресс','spike':'Пик','soak':'45 с'}
for key,v in metrics['profiles'].items():
 rows.append([names[key],v['requests'],v['requestsPerSecond'],v['p50'],v['p95'],v['p99'],v['errors']])
table(['Профиль','Запросы','запр./с','p50, мс','p95, мс','p99, мс','Ошибки'],rows)
plt.rcParams.update({'font.family':'serif','font.serif':['Times New Roman'],'font.size':12})
fig,ax=plt.subplots(figsize=(10,4))
keys=list(metrics['profiles']);values=[metrics['profiles'][k]['p95'] for k in keys]
bars=ax.bar([names[k] for k in keys],values,color=['#dddddd','#777777','#444444','#bbbbbb'],edgecolor='black')
ax.axhline(2000,color='black',linestyle='--',label='Порог p95 = 2000 мс')
ax.set_ylabel('p95 HTTP, мс');ax.set_title('Задержка по профилям');ax.legend()
for bar,value in zip(bars,values):ax.text(bar.get_x()+bar.get_width()/2,value+70,f'{value:.0f}',ha='center')
fig.tight_layout();fig.savefig(ASSETS/'load-p95.png',dpi=180);plt.close(fig)
figure(ASSETS/'load-p95.png','p95 и установленный порог',height=8)
p('Нагрузочный и короткий длительный профили выполнили порог p95 менее двух секунд. Стрессовый профиль показал 2183,71 мс, пиковый — 4954,79 мс. Порог времени для этих двух воздействий нарушен. Во всех четырёх профилях HTTP-ошибок 0; все 80 созданных подписок дошли до COMPLETED, зависших циклов после ожидания 0.')

page('8.4 Поведение во времени и трактовка результатов')
fig,axes=plt.subplots(2,2,figsize=(11,7))
for ax,key in zip(axes.flat,keys):
 samples=load('samples-'+key+'.json')
 ax.scatter([s['second'] for s in samples],[s['milliseconds'] for s in samples],s=3,c='#444444',alpha=.4)
 ax.axhline(2000,color='black',linestyle='--',linewidth=.8)
 ax.set_title(names[key]);ax.set_xlabel('Время от начала, с');ax.set_ylabel('HTTP, мс');ax.grid(alpha=.2)
fig.tight_layout();fig.savefig(ASSETS/'load-series.png',dpi=170);plt.close(fig)
figure(ASSETS/'load-series.png','Измерения каждого запроса по времени профиля',height=11)
p('Пиковый профиль создаёт очередь одновременных запросов, поэтому задержка растёт даже при сохранении успешных ответов. Переход к двум пользователям снижает давление на общий хост. В коротком длительном профиле p95 составила 87,85 мс. Эти значения характеризуют данный набор чтений и ограниченную долю записей.')
p('Для улучшения под высокой нагрузкой первыми кандидатами являются пагинация списков, ограничение объёма отдаваемых историй, пул межсервисных HTTP-соединений и отдельные ресурсы для хранилищ. Масштабирование планировщика потребует аренды/блокировки циклов между рабочими процессами. Перечисленные изменения являются направлением развития, а приведённые графики отражают измеренную текущую реализацию.')

page('8.5 Восстановление и автоматическое расписание')
table(['Эксперимент','Фактический результат'],[
('Остановить Payment, создать подписку, перезапустить Subscription','После возвращения Payment цикл завершился. Один исходный orderId сохранился.'),
('Время ожидания после восстановления',str(recovery['recoverySeconds'])+' с до COMPLETED.'),
('Перенести nextAt событием TestDueDateAdvanced','Планировщик создал второй цикл автоматически.'),
('Время второго автоматического цикла',str(recovery['scheduledCycleSeconds'])+' с.'),
('Дважды завершить доставку','DELIVERED и одно сообщение DeliveryCompleted со статусом SENT.'),
('Rebuild подписки','Состояние, история и циклы совпали с состоянием до восстановления.')])
p('В проверке расписания дата перенесена отдельным тестовым событием, чтобы воспроизвести наступление периода без ожидания семи суток. Обычная пользовательская подписка использует реальные интервалы. Досрочная кнопка заказа вызывает отдельную команду renew и также создаёт очередной номер цикла.')
p('Восстановление проверяет сохранение процесса на диске и идемпотентность внешних шагов. Общие ограничения локального стенда остаются на уровне одного Docker-хоста, одного брокера каждого типа и общего тома. Резервное копирование и отказ целого узла в этих опытах не моделировались.')
h('8.6 Воспроизводимые команды')
code('cd D:\\architecture_IT_Dankov\\labs-7-9\n.\\start-store.ps1\npython scripts/check_subscription.py\npython scripts/check_recovery.py\npython scripts/load_subscription.py\ndocker compose exec order python -m pytest -q tests')
p('Для нагрузочного скрипта на хосте требуется httpx. Конфигурация RATE_LIMIT=20000 соответствует описанному прогону. Повторные проверки создают тестовые учётные записи и заказы; файлы JSON и снимки интерфейса сохраняются в reports/course.')

page('9. Заключение',1)
p('Реализован Marketplace «Ритм» для интернет-торговли товарами по подписке. Восемь бизнес-сервисов поддерживают регистрацию, каталог, подписку, регулярный заказ, учебную оплату, доставку, уведомление и аналитику. Браузерный магазин предоставляет покупателю витрину и кабинет, а администратору — сценарии отказа и контроль доставки.')
p('Главный результат архитектурной части — сохраняемый процесс recurring-заказа. Subscription использует Event Sourcing для состояния подписки и отдельную таблицу выполнения Saga. Order хранит журнал с версией агрегата. Идемпотентные ключи объединяют заказ периода, платёж, доставку и уведомление. Ошибки оплаты и доставки приводят к проверенной компенсации, а перезапуск координатора продолжает незавершённый цикл.')
p('Kafka обновляет модель чтения заказа и Analytics. RabbitMQ доставляет сообщения кабинета с Outbox/Inbox. Контроль доступа основан на JWT, роли и владельце. Prometheus, Loki и Jaeger дают оператору метрики, журналы и трассы. Исходные лабораторные материалы использованы для объяснения развития этих решений.')
p('Функциональные, негативные, браузерные и восстановительные проверки завершились успешно. В четырёх профилях получено 8162 HTTP-запроса без ошибок и 80 завершённых подписочных циклов. При стрессе и пике измеренное p95 превысило выбранный порог двух секунд. Это определяет предел проверенной отзывчивости текущего локального стенда и направления его оптимизации.')
p('Для эксплуатации за пределами учебного проекта нужны внешний идемпотентный платёжный провайдер, физическая доставка, защищённые сервисные идентичности, резервирование данных и координация нескольких планировщиков. Измерения и выводы работы относятся к реализованному локальному Marketplace и приложенным протоколам.')

page('Список литературы',1).style=d.styles['Title']
references=[
'Ричардсон К. Микросервисы. Паттерны разработки и рефакторинга. СПб. Питер, 2019. Главы о Saga, Event Sourcing, CQRS и межсервисном взаимодействии.',
'Мартин Р., Мартин М. Принципы, паттерны и методики гибкой разработки на языке C#. Материал из папки курса. Раздел о принципах объектно-ориентированного проектирования.',
'Сюй А. System Design. Подготовка к сложному интервью. СПб. Питер, 2022. Главы о масштабировании, ограничителе трафика и уведомлениях.',
'Фримен Э., Робсон Э., Сьерра К., Бейтс Б. Head First. Паттерны проектирования. 2-е изд. СПб. Питер, 2022. Раздел об адаптерах.',
'Материалы курса. Lec_03.БД и презентация к лекции 03. Индексы, транзакции, репликация, масштабирование и резервное копирование.',
'Материалы курса. Lection_01. ООП, паттерны и антипаттерны. Lection 2. Programming. SOLID и поддерживаемость кода.',
'Даньков В.Е. ЛР1 по архитектуре информационных систем. Архитектурная схема и варианты использования Marketplace.',
'Даньков В.Е., Ашов Н.А. Отчёты ЛР2. Auth, Catalog, Docker Compose, NGINX, Consul и реплики.',
'Даньков В.Е. Отчёт ЛР3 и задание Л3. Документирование REST и GraphQL.',
'Учебные задания Л4 и Л5, соответствующие чек-листы. Saga через RabbitMQ, gRPC и Circuit Breaker.',
'Даньков В.Е. Отчёты ЛР6 в marketplace и labs-7-9. CQRS, Event Sourcing, Kafka и аналитическая проекция.',
'Даньков В.Е. Отчёт ЛР7. JWT, bcrypt, RBAC и ограничение запросов.',
'Даньков В.Е. Отчёт ЛР8. Метрики, логи, трассировка и дашборды.',
'Даньков В.Е. Отчёт ЛР9. Сквозная покупка, нагрузка k6 и остановка реплики.',
'Даньков В.Е. Исправленные отчёты Transactional Outbox и Transactional Inbox. Протоколы повторной доставки и восстановления.',
'Marketplace «Ритм». Исходный код labs-7-9 и протоколы reports/course. OpenAPI, SQL-схемы, functional.json, recovery.json, load-results.json, samples-*.json. Версия испытаний от 05.12.2026.'
]
for i,text in enumerate(references,1):
 q=d.add_paragraph(f'[{i}] '+text);q.paragraph_format.line_spacing=1.0;q.paragraph_format.space_after=Pt(6)
 for run in q.runs:run.font.size=Pt(12)
for part in [d.part,d.part._styles_part,sec.footer.part]:
 for e in part.element.xpath('.//w:rFonts'):
  for attr in list(e.attrib):
   if 'theme' in attr.lower():del e.attrib[attr]
  for attr in ('ascii','hAnsi','eastAsia','cs'):e.set(qn('w:'+attr),'Times New Roman')
 for e in part.element.xpath('.//w:color'):
  for attr in list(e.attrib):del e.attrib[attr]
  e.set(qn('w:val'),'000000')
for number in (1,2):
 name='TOC '+str(number)
 if name not in d.styles:d.styles.add_style(name,WD_STYLE_TYPE.PARAGRAPH)
 style=d.styles[name];style.font.name='Times New Roman';style.font.size=Pt(11);style.font.color.rgb=RGBColor(0,0,0)
 style.paragraph_format.line_spacing=1;style.paragraph_format.space_after=Pt(3)
d.save(DEST)
print('Saved',DEST,'figures',figure_number)
