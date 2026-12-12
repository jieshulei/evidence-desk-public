from playwright.sync_api import sync_playwright
import sys,io,csv
url=sys.argv[1] if len(sys.argv)>1 else 'http://127.0.0.1:8918/'
with sync_playwright() as p:
 b=p.chromium.launch(channel='chrome')
 c=b.new_context()
 for w,h in [(1440,900),(390,844),(360,780),(930,770)]:
  a=c.new_page();a.set_viewport_size(dict(width=w,height=h))
  errors=[];req=[]
  a.on('pageerror',lambda e:errors.append(str(e)))
  a.on('request',lambda r:req.append(r.url))
  a.goto(url,wait_until='domcontentloaded',timeout=60000)
  a.set_default_timeout(8000)
  a.get_by_text('待发布参数',exact=True).wait_for()
  if w==1440:print(a.locator('body').aria_snapshot()[:450],flush=True)
  click=lambda s:a.get_by_role('button',name=s,exact=True).click()
  for k,s in enumerate(['无线耳机','便携投影','随行水杯']):
   click(s)
   assert a.locator('body').evaluate('x=>x.scrollWidth')<=w
   assert len(a.locator('.claims small').all_text_contents())==4
   click('采用规格值')
   assert '一致' in a.locator('.feedback').inner_text()
   click('撤销')
   assert '冲突' in a.locator('.feedback').inner_text()
  click('无线耳机')
  assert '降噪关闭' in a.locator('.feedback').inner_text()
  click('采用规格值')
  click('下一条待处理')
  assert '单耳重量' in a.locator('#inspector > strong').inner_text()
  a.locator('a.studyLink').click()
  a.get_by_text('只差一个 H，转速一样吗？').wait_for()
  assert not a.locator('.prediction').count()
  click('冲突')
  assert '3300' in a.locator('.reveal h2').inner_text()
  assert a.locator('.prediction').count()==3 and a.locator('.miss').count()==2
  click('下一题')
  click('一致')
  assert '12 A' in a.locator('.reveal h2').inner_text() and a.locator('.miss').count()==3
  click('下一题')
  click('一致')
  assert '判断正确' in a.locator('.reveal h2').inner_text()
  assert '408/500' in a.locator('.bars').inner_text()
  click('新品牌')
  assert '226/300' in a.locator('.bars').inner_text()
  a.locator('.lab input[type=range]').fill('1')
  assert '/30' in a.locator('.bars').inner_text()
  assert a.locator('body').evaluate('x=>x.scrollWidth')<=w
  a.locator('.lab a.home').click()
  assert '单耳重量' in a.locator('#inspector > strong').inner_text()
  click('粘贴自己的数据')
  a.locator('form textarea').first.fill('bad')
  click('开始核查');a.get_by_role('alert').wait_for()
  a.locator('form textarea').first.fill('A\t长度\t通用\t1.5 m\nB | 宽度 | 通用 | 1 cm\nB | 宽度 | 通用 | 2 cm')
  a.locator('form textarea').last.fill('A | 长度 | 通用 | 150 cm\nB | 宽度 | 通用 | 1 cm\nA | 长度 | 室外 | 1.5 m\n=TEST | 尺寸 | 默认 | 3')
  click('开始核查')
  assert a.locator('.claims small').all_text_contents()==['一致','待核实','待核实','待核实']
  with a.expect_download() as d:click('导出报告')
  data=list(csv.reader(io.StringIO(d.value.path().read_text(encoding='utf-8-sig'))))
  assert len(data)==5 and data[-1][0]=="'=TEST"
  a.locator('.catalog nav a[href="#camera"]').click()
  a.locator('.paper img').evaluate('x=>x.decode()')
  assert a.locator('.region').count()==4
  click('亲手改参数')
  a.locator('.swap').click()
  assert '一致' in a.locator('.outcome').inner_text()
  a.locator('a.home').click()
  a.get_by_text("待发布参数",exact=True).wait_for()
  assert a.locator('.claims small').count()==4
  assert not errors and not any('/api/' in x for x in req)
  print(w,'OK',flush=True);a.close()
 b.close()
