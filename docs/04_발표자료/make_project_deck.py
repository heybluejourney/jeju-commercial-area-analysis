"""프로젝트 발표 PPT 생성 (python-pptx). 대본 md의 장별 인용문을 발표자 노트로 넣는다.

실행 (저장소 루트에서, 필요한 패키지: python-pptx, Pillow, lxml):
    python docs/04_발표자료/make_project_deck.py . <임시폴더>
대본(프로젝트발표_대본.md)을 고친 뒤 다시 실행하면 발표자 노트도 함께 바뀐다.
15분판은 SKIP에 적은 원래 번호의 장을 빼고 21장을 만든다. SKIP을 비우면 29장(약 22분)판이다
(그때는 29장 대본이 필요하다).
글꼴은 제주소비인사이트_최종발표.pptx와 같은 나눔스퀘어라운드로 바꾸고 그 파일의 내장 글꼴을 옮겨 넣는다(맨 아래 embed_nanum).
"""
import re
import sys
from pathlib import Path

from lxml import etree
from PIL import Image
from pptx import Presentation
from pptx.chart.data import CategoryChartData
from pptx.dml.color import RGBColor
from pptx.enum.chart import XL_CHART_TYPE, XL_LABEL_POSITION
from pptx.enum.dml import MSO_LINE
from pptx.enum.shapes import MSO_CONNECTOR, MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.oxml.ns import qn
from pptx.util import Inches, Pt

ROOT = Path(sys.argv[1])
TMP = Path(sys.argv[2])
OUT = ROOT / 'docs/04_발표자료/제주소비인사이트_프로젝트발표.pptx'
SCRIPT_MD = ROOT / 'docs/04_발표자료/프로젝트발표_대본.md'

FONT = '맑은 고딕'
MONO = 'Consolas'

NAVY = '13294B'
NAVY2 = '1D3A66'
TEAL = '0F766E'
TEAL_SOFT = 'E6F4F2'
TEAL_LIGHT = '5EEAD4'
ORANGE = 'F97316'
ORANGE_TEXT = 'C2410C'
ORANGE_LIGHT = 'FDBA74'
BG = 'F6F7F9'
WHITE = 'FFFFFF'
BORDER = 'E3E6EB'
TEXT = '1F2933'
MUTED = '616E7C'
LIGHT_MUTED = 'B8C2D0'
SUB = {'sub1': '0F766E', 'sub2': 'F97316', 'sub3': '4D7C0F', 'sub4': 'CA8A04', 'sub5': '7C3AED'}
SUB_TEXT = {'sub1': '0F766E', 'sub2': 'C2410C', 'sub3': '4D7C0F', 'sub4': 'A16207', 'sub5': '7C3AED'}

prs = Presentation()
prs.slide_width = Inches(13.333)
prs.slide_height = Inches(7.5)
BLANK = prs.slide_layouts[6]


def rgb(h):
    return RGBColor.from_string(h)


def style_run(run, size, color, bold=False, font=FONT, italic=False):
    f = run.font
    f.size = Pt(size)
    f.bold = bold
    f.italic = italic
    f.color.rgb = rgb(color)
    f.name = font
    rpr = run._r.get_or_add_rPr()
    for tag in ('a:ea', 'a:cs'):
        el = rpr.find(qn(tag))
        if el is None:
            el = etree.SubElement(rpr, qn(tag))
        el.set('typeface', font)


def txt(slide, x, y, w, h, paras, size=14, color=TEXT, bold=False, align='l', anchor='t',
        font=FONT, margin=0.0, line=None, space_after=0, name=None):
    """paras: str | list[str | list[(text, dict)]]"""
    tb = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
    if name:
        tb.name = name
    tf = tb.text_frame
    tf.word_wrap = True
    m = Inches(margin)
    tf.margin_left = tf.margin_right = tf.margin_top = tf.margin_bottom = m
    tf.vertical_anchor = {'t': MSO_ANCHOR.TOP, 'm': MSO_ANCHOR.MIDDLE, 'b': MSO_ANCHOR.BOTTOM}[anchor]
    if isinstance(paras, str):
        paras = paras.split('\n')
    for i, p in enumerate(paras):
        para = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        para.alignment = {'l': PP_ALIGN.LEFT, 'c': PP_ALIGN.CENTER, 'r': PP_ALIGN.RIGHT}[align]
        if line:
            para.line_spacing = line
        if space_after:
            para.space_after = Pt(space_after)
        runs = [(p, {})] if isinstance(p, str) else p
        for text, o in runs:
            r = para.add_run()
            r.text = text
            style_run(r, o.get('size', size), o.get('color', color), o.get('bold', bold),
                      o.get('font', font), o.get('italic', False))
    return tb


def rect(slide, x, y, w, h, fill=WHITE, line=None, radius=0.06, line_w=1.0, shadow=False, name=None):
    shp_type = MSO_SHAPE.ROUNDED_RECTANGLE if radius else MSO_SHAPE.RECTANGLE
    s = slide.shapes.add_shape(shp_type, Inches(x), Inches(y), Inches(w), Inches(h))
    if radius:
        s.adjustments[0] = radius
    if fill is None:
        s.fill.background()
    else:
        s.fill.solid()
        s.fill.fore_color.rgb = rgb(fill)
    if line:
        s.line.color.rgb = rgb(line)
        s.line.width = Pt(line_w)
    else:
        s.line.fill.background()
    if not shadow:
        sp = s._element.spPr
        etree.SubElement(sp, qn('a:effectLst'))
    if name:
        s.name = name
    s.text_frame.text = ''
    return s


def circle(slide, x, y, d, fill, text='', size=14, color=WHITE, bold=True):
    s = slide.shapes.add_shape(MSO_SHAPE.OVAL, Inches(x), Inches(y), Inches(d), Inches(d))
    s.fill.solid()
    s.fill.fore_color.rgb = rgb(fill)
    s.line.fill.background()
    etree.SubElement(s._element.spPr, qn('a:effectLst'))
    tf = s.text_frame
    tf.margin_left = tf.margin_right = tf.margin_top = tf.margin_bottom = 0
    tf.vertical_anchor = MSO_ANCHOR.MIDDLE
    p = tf.paragraphs[0]
    p.alignment = PP_ALIGN.CENTER
    if text:
        r = p.add_run()
        r.text = text
        style_run(r, size, color, bold)
    return s


def arrow(slide, x1, y1, x2, y2, color=MUTED, width=1.75, dash=False):
    c = slide.shapes.add_connector(MSO_CONNECTOR.STRAIGHT, Inches(x1), Inches(y1), Inches(x2), Inches(y2))
    c.line.color.rgb = rgb(color)
    c.line.width = Pt(width)
    if dash:
        c.line.dash_style = MSO_LINE.DASH
    ln = c.line._get_or_add_ln()
    te = etree.SubElement(ln, qn('a:tailEnd'))
    te.set('type', 'triangle')
    te.set('w', 'med')
    te.set('len', 'med')
    return c


def line(slide, x1, y1, x2, y2, color=BORDER, width=1.0, dash=False):
    c = slide.shapes.add_connector(MSO_CONNECTOR.STRAIGHT, Inches(x1), Inches(y1), Inches(x2), Inches(y2))
    c.line.color.rgb = rgb(color)
    c.line.width = Pt(width)
    if dash:
        c.line.dash_style = MSO_LINE.DASH
    return c


def bg(slide, color):
    f = slide.background.fill
    f.solid()
    f.fore_color.rgb = rgb(color)


def table(slide, x, y, w, col_w, rows, row_h=0.45, head_fill=NAVY, size=13, head_size=13,
          cell_colors=None, bold_first_col=False):
    nrows, ncols = len(rows), len(rows[0])
    gt = slide.shapes.add_table(nrows, ncols, Inches(x), Inches(y), Inches(w), Inches(row_h * nrows))
    tbl = gt.table
    tbl.first_row = True
    tbl.horz_banding = False
    for i, cw in enumerate(col_w):
        tbl.columns[i].width = Inches(cw)
    for r in range(nrows):
        tbl.rows[r].height = Inches(row_h)
        for c in range(ncols):
            cell = tbl.cell(r, c)
            cell.margin_left = cell.margin_right = Inches(0.12)
            cell.margin_top = cell.margin_bottom = Inches(0.03)
            cell.vertical_anchor = MSO_ANCHOR.MIDDLE
            cell.fill.solid()
            if r == 0:
                cell.fill.fore_color.rgb = rgb(head_fill)
            else:
                cell.fill.fore_color.rgb = rgb(WHITE if r % 2 else 'F3F5F8')
            val = rows[r][c]
            tf = cell.text_frame
            tf.word_wrap = True
            p = tf.paragraphs[0]
            runs = [(val, {})] if isinstance(val, str) else val
            for text, o in runs:
                run = p.add_run()
                run.text = text
                if r == 0:
                    style_run(run, head_size, WHITE, True)
                else:
                    color = o.get('color', TEXT)
                    if cell_colors and (r, c) in cell_colors:
                        color = cell_colors[(r, c)]
                    style_run(run, o.get('size', size), color,
                              o.get('bold', bold_first_col and c == 0))
    return gt


SLIDE_NO = [0]
ALL_NO = [0]
# 15분 발표판: 29장 원고 중 빼는 장 (원래 번호). 빼는 장은 버리는 Presentation에 그려 저장하지 않는다
SKIP = {2, 8, 11, 12, 17, 18, 22, 26}
JUNK = Presentation()


def new_slide():
    ALL_NO[0] += 1
    if ALL_NO[0] in SKIP:
        return JUNK.slides.add_slide(JUNK.slide_layouts[6])
    SLIDE_NO[0] += 1
    return prs.slides.add_slide(BLANK)


def content_slide(label, title, subtitle=None):
    s = new_slide()
    bg(s, BG)
    txt(s, 0.6, 0.42, 8, 0.35, label, size=14, color=TEAL, bold=True, name='섹션')
    txt(s, 0.6, 0.72, 12.1, 0.75, title, size=30, color=TEXT, bold=True, name='제목')
    if subtitle:
        txt(s, 0.6, 1.42, 12.1, 0.4, subtitle, size=16, color=MUTED, name='부제')
    txt(s, 0.6, 7.0, 6, 0.3, '제주 소비 인사이트 대시보드 · 3팀 프로젝트 발표', size=10, color=MUTED)
    txt(s, 11.75, 7.0, 1.0, 0.3, str(SLIDE_NO[0]), size=10, color=MUTED, align='r')
    return s


def dark_slide():
    s = new_slide()
    bg(s, NAVY)
    return s


# ───────────── 발표자 노트: 대본 md에서 읽기 ─────────────
def load_notes():
    text = SCRIPT_MD.read_text(encoding='utf-8')
    notes = {}
    parts = re.split(r'^## (\d+)장\.[^\n]*$', text, flags=re.M)
    for i in range(1, len(parts), 2):
        n = int(parts[i])
        body = parts[i + 1].split('\n---')[0]
        lines = []
        for ln in body.splitlines():
            if ln.startswith('>'):
                t = ln[1:].strip()
                t = t.replace('**', '').replace('`( 쉼 )`', '(쉼)').replace('`', '')
                lines.append(t)
        notes[n] = re.sub(r'\n{3,}', '\n\n', '\n'.join(lines)).strip()
    return notes


NOTES = load_notes()

# ───────────── 이미지 준비 ─────────────
hero = Image.open(ROOT / 'docs/images/main_대시보드_전체화면.png').convert('RGB')
hero.crop((0, 0, 1440, 900)).save(TMP / 'hero.jpg', quality=90)
erd = Image.open(ROOT / 'docs/images/전체_DB_ERD_한글.png').convert('RGB')
erd.crop((20, 160, 2460, 1810)).save(TMP / 'erd.png')

# ═════════════ 1. 표지 ═════════════
s = dark_slide()
txt(s, 0.8, 0.9, 6, 0.4, '3팀 프로젝트 발표', size=16, color=TEAL_LIGHT, bold=True)
txt(s, 0.8, 1.4, 6.4, 1.9, ['공공데이터로 해 본', '1인 1주제 풀스택'], size=40, color=WHITE, bold=True, line=1.1)
txt(s, 0.8, 3.35, 6.4, 0.5, '제주 소비 인사이트 대시보드 프로젝트', size=20, color='DCE3EC', bold=True)
txt(s, 0.8, 3.85, 6.4, 0.4, '큰 주제 하나 · 서브 주제 다섯 · 한 사람이 끝까지', size=15, color=LIGHT_MUTED)
members = [('sub1', '지역별 방문객 소비 · 윤보라'), ('sub2', '도민 외식 · 유입 소비 · 송지영'),
           ('sub3', '점포 · 경쟁 강도 · 김경훈 (리더)'), ('sub4', '시간대 · 연령대 소비 · 김현빈'),
           ('sub5', '물가와 실질 소비 · 양수연')]
for i, (k, v) in enumerate(members):
    yy = 4.6 + i * 0.4
    circle(s, 0.82, yy + 0.05, 0.18, SUB[k])
    txt(s, 1.15, yy, 5.8, 0.34, [[(k + '  ', {'bold': True, 'color': WHITE}), (v, {})]], size=14, color='DCE3EC')
rect(s, 7.35, 1.55, 5.4, 3.55, fill=WHITE, radius=0.04)
s.shapes.add_picture(str(TMP / 'hero.jpg'), Inches(7.5), Inches(1.7), Inches(5.1), Inches(3.19))
txt(s, 7.35, 5.25, 5.4, 0.3, '실제 서비스 메인 화면', size=11, color=LIGHT_MUTED, align='c')
txt(s, 7.0, 6.75, 5.75, 0.3, '2026.12.08 ~ 12.23 · 발표 김경훈', size=12, color=LIGHT_MUTED, align='r')

# ═════════════ 2. 발표 순서 ═════════════
s = content_slide('발표 순서', '프로젝트를 열 갈래로 설명합니다',
                  '서비스 소개가 아니라 프로젝트 자체: 어떤 의도로, 어떤 구조로, 어떻게 함께 만들었는지')
items = [('01', '기획 의도', '3~4'), ('02', '역할 · 일정', '5~6'), ('03', '데이터 · 아키텍처', '7~9'),
         ('04', '프로젝트 구조', '10~12'), ('05', 'ERD', '13~14'), ('06', 'LLM · 인사이트', '15~17'),
         ('07', '대시보드 시연', '18~21'), ('08', '협업 · 품질', '22~24'), ('09', '트러블슈팅 사례', '25~27'),
         ('10', '회고', '28')]
hi = {'06', '07', '09'}
for i, (no, head, rng) in enumerate(items):
    r, c = divmod(i, 5)
    x = 0.6 + c * 2.475
    y = 2.2 + r * 2.35
    rect(s, x, y, 2.25, 2.05, fill=NAVY if no in hi else WHITE, line=None if no in hi else BORDER)
    txt(s, x + 0.25, y + 0.2, 1.8, 0.7, no, size=30, color=(TEAL_LIGHT if no in hi else TEAL), bold=True)
    txt(s, x + 0.25, y + 0.95, 1.9, 0.6, head, size=16, color=(WHITE if no in hi else TEXT), bold=True)
    txt(s, x + 0.25, y + 1.5, 1.9, 0.35, rng + '장', size=12, color=(LIGHT_MUTED if no in hi else MUTED))

# ═════════════ 3. 기획 의도 ═════════════
s = content_slide('01  기획 의도', '큰 주제 하나, 작은 주제 다섯, 한 사람이 끝까지',
                  '이 프로젝트는 세 가지 의도로 시작했습니다')
cards = [('01', '공공데이터를 직접 다룬다',
          '정리된 예제가 아니라 공공데이터포털 · 제주관광빅데이터플랫폼 · KOSIS의 실제 자료를 찾고, 받고, 고치고, 적재한다'),
         ('02', '큰 주제 → 서브 주제 5개',
          '팀 전체가 하나의 큰 주제(제주 소비)를 공유하고, 그 안에서 겹치지 않는 서브 주제 5개로 나눈다'),
         ('03', '1인 1주제 풀스택',
          '프론트 / 백엔드로 나누지 않고 수집 → 가공 → DB → API → AI → 화면을 한 사람이 모두 만든다')]
for i, (no, head, body) in enumerate(cards):
    x = 0.6 + i * 4.15
    rect(s, x, 2.05, 3.85, 3.15, fill=WHITE, line=BORDER)
    txt(s, x + 0.35, 2.3, 2, 0.7, no, size=34, color=TEAL, bold=True)
    txt(s, x + 0.35, 3.05, 3.2, 0.5, head, size=18, color=TEXT, bold=True)
    txt(s, x + 0.35, 3.65, 3.2, 1.5, body, size=14, color=MUTED, line=1.15)
rect(s, 0.6, 5.5, 12.15, 1.15, fill=NAVY)
txt(s, 0.95, 5.5, 11.5, 1.15, [[('목표  ', {'color': TEAL_LIGHT, 'bold': True}),
                                ('다섯 명 모두가 ', {}), ('데이터 수집부터 화면까지 전 과정', {'bold': True, 'color': ORANGE_LIGHT}),
                                ('을 한 번씩 경험하는 것', {})]], size=20, color=WHITE, anchor='m')

# ═════════════ 4. 왜 제주 소비 ═════════════
s = content_slide('01  기획 의도', '큰 주제는 다섯 갈래로 나뉠 수 있어야 했다', '그래서 「제주 소비」를 골랐습니다')
conds = [('여러 출처 · 여러 형식', '공공데이터가 API · CSV · 통계 파일로 흩어져 있어 모두가 수집을 골고루 경험'),
         ('같은 지역, 같은 기준', '읍면동 · 월이라는 공통 기준으로 주제끼리 데이터를 묶을 수 있음'),
         ('질문이 여러 갈래', '도민과 관광객이 섞인 소비라 누가 · 언제 · 어디서 · 무엇에 · 얼마나가 모두 질문이 됨')]
for i, (head, body) in enumerate(conds):
    y = 2.1 + i * 1.5
    circle(s, 0.6, y + 0.05, 0.6, TEAL, str(i + 1), size=18)
    txt(s, 1.4, y, 4.6, 0.45, head, size=18, color=TEXT, bold=True)
    txt(s, 1.4, y + 0.48, 4.7, 0.9, body, size=14, color=MUTED, line=1.1)
rect(s, 6.55, 3.55, 2.2, 1.1, fill=NAVY, radius=0.12)
txt(s, 6.55, 3.55, 2.2, 1.1, ['큰 주제', [('제주 소비', {'size': 20, 'bold': True})]], size=12,
    color=WHITE, align='c', anchor='m')
subs = [('sub1', '누가 · 어디서', '지역별 방문객 유형 소비'), ('sub2', '무엇에', '도민 외식 · 유입 대비 소비'),
        ('sub3', '어디에 무엇이', '점포 · 경쟁 강도'), ('sub4', '언제 · 누가', '시간대 · 연령대 소비'),
        ('sub5', '얼마나 (실질)', '물가와 실질 소비')]
for i, (k, q, name) in enumerate(subs):
    y = 2.0 + i * 0.86
    arrow(s, 8.75, 4.1, 9.55, y + 0.36, color=LIGHT_MUTED, width=1.25)
    rect(s, 9.6, y, 3.15, 0.72, fill=SUB[k], radius=0.12)
    txt(s, 9.8, y, 2.9, 0.72, [[(k + '  ', {'bold': True}), (q, {'bold': True})], [(name, {'size': 12})]],
        size=14, color=WHITE, anchor='m')

# ═════════════ 5. 역할 분담 ═════════════
s = content_slide('02  역할 · 일정', '직무가 아니라 주제로 나눴다', '한 사람이 한 주제를 맡고, 자료를 받는 방식도 서로 다르게 나눴습니다')
rows = [['폴더', '담당', '주제', '사용 데이터', '받는 방식'],
        ['sub1', '윤보라', '지역별 도민 · 관광객 소비', 'BC카드 소비, SKT 방문객', 'CSV 다운로드(로그인)'],
        ['sub2', '송지영', '도민 외식 · 유입 대비 소비', '내비 도착, 음식점 세부, 외식물가', 'CSV + 웹 조회 JSON'],
        ['sub3', '김경훈', '점포 · 경쟁 강도', '상가(상권)정보', '공공데이터포털 오픈API'],
        ['sub4', '김현빈', '시간대 · 연령대 소비', '시간대별 카드 이용금액, 특일 정보', 'CSV + 오픈API'],
        ['sub5', '양수연', '물가와 실질 소비', '제주 물가지수, 소비자동향조사', '오픈API + KOSIS 파일']]
cc = {(r, 0): SUB_TEXT['sub%d' % r] for r in range(1, 6)}
table(s, 0.6, 2.0, 12.15, [1.0, 1.25, 3.2, 3.9, 2.8], rows, row_h=0.46, cell_colors=cc, bold_first_col=True)
rect(s, 0.6, 5.1, 5.95, 1.6, fill=WHITE, line=BORDER)
txt(s, 0.9, 5.25, 5.4, 0.4, '직무 기준 (프론트 / 백엔드 / 데이터)', size=16, color=MUTED, bold=True)
txt(s, 0.9, 5.7, 5.4, 0.9, ['장점  한 분야를 깊게', '단점  전체 흐름을 모르는 사람이 생김'], size=14, color=MUTED, space_after=4)
rect(s, 6.8, 5.1, 5.95, 1.6, fill=TEAL_SOFT, line=TEAL, line_w=1.5)
txt(s, 7.1, 5.25, 5.4, 0.4, '주제 기준 (우리 선택)', size=16, color=TEAL, bold=True)
txt(s, 7.1, 5.7, 5.5, 0.9, [[('장점  ', {'bold': True}), ('모두가 전 과정을 경험, 담당 범위가 분명', {})],
                            [('단점  ', {'bold': True}), ('같은 문제를 각자 겪음 → ', {}), ('공통 영역', {'bold': True, 'color': ORANGE_TEXT}), ('으로 해결', {})]],
    size=14, color=TEXT, space_after=4)

# ═════════════ 6. 일정 ═════════════
s = content_slide('02  역할 · 일정', '2주, 여섯 단계로 진행했다', '데이터 확인 → 공통 기반 → 주제별 병렬 개발 → 통합과 공통화')
x0, dw, y0, rh = 3.0, 9.75 / 16, 2.35, 0.5
for d in range(16):
    xx = x0 + d * dw
    txt(s, xx, 1.95, dw, 0.3, '%02d' % (8 + d), size=11, color=MUTED, align='c')
    if d:
        line(s, xx, 2.3, xx, y0 + 7 * rh, color='E9ECF0', width=0.75)
phases = [('0  확정 · 검증', 0, 1, NAVY), ('1  공통 기반', 0, 2, NAVY), ('2  수집 · 가공 · 적재', 1, 3, TEAL),
          ('3  API · 인사이트', 3, 4, TEAL), ('4  대시보드', 3, 5, TEAL), ('5  통합 · QA · 공통화', 8, 7, ORANGE),
          ('6  산출물', 13, 3, ORANGE)]
for i, (name, st, ln_, col) in enumerate(phases):
    y = y0 + i * rh
    txt(s, 0.6, y, 2.35, rh, name, size=14, color=TEXT, bold=True, anchor='m')
    rect(s, x0 + st * dw + 0.03, y + 0.09, ln_ * dw - 0.06, rh - 0.18, fill=col, radius=0.3)
mx = x0 + 7 * dw
line(s, mx, 2.3, mx, y0 + 7 * rh + 0.1, color=ORANGE_TEXT, width=1.5, dash=True)
txt(s, mx + 0.08, y0 + 7 * rh - 0.05, 3.5, 0.3, '12/15 AI 서버 목업 → 실제 모델', size=11, color=ORANGE_TEXT, bold=True)
notes6 = [('첫날', '데이터가 실제로 있는지부터 확인'),
          ('1~2일차', '공통 기반을 먼저 만들어 공유'),
          ('마지막 주', '드러난 문제를 공통 코드로 정리')]
for i, (h, b) in enumerate(notes6):
    x = 0.6 + i * 4.15
    rect(s, x, 6.05, 3.85, 0.8, fill=WHITE, line=BORDER)
    txt(s, x + 0.2, 6.05, 3.5, 0.8, [[(h + '  ', {'bold': True, 'color': TEAL}), (b, {})]], size=14, color=TEXT, anchor='m')

# ═════════════ 7. 공공데이터 ═════════════
s = content_slide('03  데이터 · 아키텍처', '출처 5곳, 자료 8종, 받는 방법 4가지', '실제 공공데이터는 기간도, 코드도 제각각이었습니다')
for i, (num, lab) in enumerate([('5', '출처'), ('8', '자료'), ('4', '받는 방법')]):
    x = 0.6 + i * 2.45
    txt(s, x, 1.95, 2.3, 0.85, num, size=44, color=TEAL, bold=True)
    txt(s, x, 2.8, 2.3, 0.35, lab, size=14, color=MUTED)
rows = [['받는 방법', '자료', '주제'],
        ['오픈API(JSON)', '상가(상권)정보, 제주 물가지수, 특일 정보', 'sub3·4·5'],
        ['CSV 다운로드(로그인)', 'BC카드, SKT 방문객, 내비 도착, 음식점 세부', 'sub1·2'],
        ['통계표 파일', '소비자동향조사(KOSIS), 시간대별 카드 이용금액', 'sub4·5'],
        ['웹 조회 JSON', '행정안전부 외식물가', 'sub2']]
table(s, 0.6, 3.4, 7.4, [2.15, 4.15, 1.1], rows, row_h=0.62, size=13, bold_first_col=True)
rect(s, 8.25, 2.0, 4.5, 2.3, fill=WHITE, line=BORDER)
txt(s, 8.5, 2.15, 4.1, 0.4, '① 기간이 제각각', size=16, color=TEXT, bold=True)
txt(s, 8.5, 2.6, 4.1, 1.6, [[('카드 소비  ', {'bold': True}), ('2020.01~2026.09 월', {})],
                            [('시간대 소비  ', {'bold': True}), ('2017.01~ 월', {})],
                            [('상가정보  ', {'bold': True}), ('2026.09 ', {}), ('한 시점', {'bold': True, 'color': ORANGE_TEXT})],
                            [('물가지수  ', {'bold': True}), ('2014~2024 ', {}), ('연 단위', {'bold': True, 'color': ORANGE_TEXT})]],
    size=14, color=MUTED, space_after=4)
rect(s, 8.25, 4.55, 4.5, 2.1, fill=NAVY)
txt(s, 8.5, 4.7, 4.1, 0.4, '② 지역 코드가 제각각', size=16, color=WHITE, bold=True)
for i, d in enumerate(['7자리', '8자리', '10자리']):
    rect(s, 8.5 + i * 1.35, 5.25, 1.2, 0.6, fill=NAVY2, radius=0.2)
    txt(s, 8.5 + i * 1.35, 5.25, 1.2, 0.6, d, size=15, color=TEAL_LIGHT, bold=True, align='c', anchor='m')
txt(s, 8.5, 6.0, 4.1, 0.5, '같은 읍면동인데 출처마다 다름 → 10장 ERD에서 해결', size=12, color=LIGHT_MUTED)

# ═════════════ 8. 기술 스택 ═════════════
s = content_slide('03  데이터 · 아키텍처', '데이터에 집중할 수 있는 가벼운 스택', '빌드 도구 없는 화면, Python 백엔드, 팀 공용 DB와 AI 서버')
stack = [('화면', '프론트엔드', 'HTML · CSS · JS\nChart.js · ECharts', '빌드 없이 바로 실행, 학습 부담이 적음', TEAL),
         ('API', '백엔드', 'FastAPI\nSQLAlchemy 2.1', 'Swagger 자동 문서, 데이터 처리에 Python', '0E5E58'),
         ('DB', '데이터베이스', 'PostgreSQL\nAlembic', '공용 1대, 주제 간 결합, 이력 관리', NAVY),
         ('AI', 'LLM 연동', '팀 공용 LLM 서버\nPOST /ai/generate', '프롬프트 4,000자, 팀 전체 1분 10회', ORANGE_TEXT),
         ('협업', '협업 도구', 'Git · GitHub PR\nCLAUDE.md', '문서 하나가 팀 규칙의 기준', '4D7C0F')]
for i, (ic, head, tech, why, col) in enumerate(stack):
    x = 0.6 + i * 2.475
    rect(s, x, 2.05, 2.25, 3.85, fill=WHITE, line=BORDER)
    circle(s, x + 0.25, 2.3, 0.8, col, ic, size=15)
    txt(s, x + 0.25, 3.3, 1.9, 0.4, head, size=13, color=MUTED, bold=True)
    txt(s, x + 0.25, 3.7, 1.9, 1.0, tech, size=15, color=TEXT, bold=True, line=1.1)
    line(s, x + 0.25, 4.85, x + 2.0, 4.85, color=BORDER)
    txt(s, x + 0.25, 5.0, 1.85, 0.85, why, size=13, color=MUTED, line=1.1)
rect(s, 0.6, 6.15, 12.15, 0.6, fill=NAVY, radius=0.2)
txt(s, 0.9, 6.15, 11.6, 0.6, [[('제약  ', {'bold': True, 'color': TEAL_LIGHT}), ('AI 서버는 프롬프트 4,000자, 팀 전체 1분 10회 → 뒤의 설계(인사이트 DB 저장)에 영향', {})]],
    size=14, color=WHITE, anchor='m')

# ═════════════ 9. 아키텍처 ═════════════
s = content_slide('03  데이터 · 아키텍처', '데이터가 화면에 오기까지 다섯 단계', '차트와 AI 인사이트는 API를 나눠 부릅니다')
boxes = [(0.6, 2.5, '① 수집 · 가공', 'collect.py → preprocess.py\n→ load.py (검증 후 적재)', TEAL),
         (3.65, 2.2, '② PostgreSQL', '팀 공용 DB 1대\n테이블 16개', NAVY),
         (6.4, 2.6, '③ FastAPI', 'router → service\n→ repository', '0E5E58'),
         (9.9, 2.85, '⑤ 대시보드', 'HTML · Chart.js\n주제별 화면 5개', '4D7C0F')]
for x, w, h, b, col in boxes:
    rect(s, x, 2.1, w, 1.6, fill=col)
    txt(s, x + 0.2, 2.2, w - 0.4, 0.45, h, size=17, color=WHITE, bold=True)
    txt(s, x + 0.2, 2.7, w - 0.4, 0.9, b, size=13, color='E2E8F0', line=1.1)
arrow(s, 3.1, 2.9, 3.65, 2.9)
arrow(s, 5.85, 2.9, 6.4, 2.9)
arrow(s, 9.0, 2.9, 9.9, 2.9)
txt(s, 9.0, 2.5, 0.9, 0.3, '/summary', size=11, color=MUTED, align='c')
rect(s, 6.4, 4.35, 2.6, 1.05, fill=ORANGE_TEXT)
txt(s, 6.6, 4.35, 2.3, 1.05, [[('④ LLM 서버', {'bold': True, 'size': 17})], '인사이트 · 질문하기'], size=13, color=WHITE, anchor='m')
arrow(s, 7.45, 3.7, 7.45, 4.35, color=ORANGE_TEXT)
arrow(s, 7.95, 4.35, 7.95, 3.7, color=ORANGE_TEXT)
txt(s, 8.1, 3.85, 1.8, 0.3, '/insight · /chat', size=11, color=ORANGE_TEXT)
arrow(s, 6.4, 4.85, 4.75, 3.72, color=ORANGE_TEXT, dash=True)
txt(s, 2.4, 4.45, 3.2, 0.8, '인사이트 결과는 DB에 저장해\n다시 씀 (common_insight)', size=12, color=ORANGE_TEXT, align='r')
for i, (h, b) in enumerate([('차트와 인사이트 API 분리', '차트는 바로, AI는 10초 안팎 → 차트가 AI를 기다리지 않음'),
                            ('브라우저는 AI를 직접 부르지 않음', '팀 토큰은 백엔드 .env에만, 반드시 백엔드를 거침')]):
    x = 0.6 + i * 6.2
    rect(s, x, 5.75, 5.95, 0.95, fill=WHITE, line=BORDER)
    txt(s, x + 0.25, 5.75, 5.5, 0.95, [[(h, {'bold': True, 'color': TEXT, 'size': 15})], b], size=13, color=MUTED, anchor='m')

# ═════════════ 10. 폴더 구조 ═════════════
s = content_slide('04  프로젝트 구조', '계층은 가로로, 주제는 세로로', '각자 자기 주제 이름이 붙은 파일만 고치면 됩니다')
tree = """AICommericalAreaAnalysis/
├── backend/
│   ├── app/
│   │   ├── main.py      라우터 등록 · 정적 서빙
│   │   ├── core/        설정 · DB 연결      (공통)
│   │   ├── common/      AI · 프롬프트 · 검증 (공통)
│   │   ├── routers/     sub1.py ~ sub5.py
│   │   ├── services/    sub1.py ~ sub5.py
│   │   ├── repositories/ sub1.py ~ sub5.py
│   │   ├── models/      sub1.py ~ sub5.py
│   │   └── schemas/     sub1.py ~ sub5.py
│   ├── collectors/  common/, sub1/ ~ sub5/
│   ├── jobs/        generate_insights.py
│   └── tests/       common/, sub1/ ~ sub5/
├── database/alembic/versions/
├── frontend/  pages/, js/common/, js/sub1~5/
├── qa/        주제별 명세 · 변이 테스트
└── docs/      설계서 · 가이드 · 트러블슈팅 · 발표"""
rect(s, 0.6, 2.0, 6.55, 4.75, fill=NAVY)
txt(s, 0.85, 2.2, 6.2, 4.5, tree.split('\n'), size=12, color='DCE3EC', font=MONO, line=1.05)
layers = ['router', 'service', 'repository', 'model', 'schema']
mx0, lw, cw2, rh2 = 7.45, 1.0, 0.86, 0.5
for j, l in enumerate(layers):
    txt(s, mx0 + lw + j * cw2, 2.0, cw2, rh2, l, size=11, color=MUTED, bold=True, align='c', anchor='m')
rows_m = [(k, k, SUB[k]) for k in SUB] + [('공통', None, NAVY)]
common_names = ['main.py', 'common/', 'core/', 'common', 'common']
for i, (lab, k, col) in enumerate(rows_m):
    y = 2.5 + i * rh2
    txt(s, mx0, y, lw, rh2, lab, size=13, color=SUB_TEXT.get(k, NAVY) if k else NAVY, bold=True, anchor='m')
    for j in range(5):
        rect(s, mx0 + lw + j * cw2 + 0.04, y + 0.06, cw2 - 0.08, rh2 - 0.12, fill=col, radius=0.15)
        t = (k + '.py') if k else common_names[j]
        txt(s, mx0 + lw + j * cw2, y, cw2, rh2, t, size=10, color=WHITE, bold=True, align='c', anchor='m')
rect(s, 7.45, 6.05, 5.3, 0.7, fill=TEAL_SOFT, line=TEAL)
txt(s, 7.6, 6.05, 5.1, 0.7, [[('자기 파일만 고침 → 충돌 최소화', {'bold': True, 'color': TEAL}), ('  ·  공통은 리더가 관리', {})]],
    size=13, color=TEXT, anchor='m')

# ═════════════ 11. sub3 예시 ═════════════
s = content_slide('04  프로젝트 구조', '한 사람의 작업 범위가 폴더로 보인다', '예시: 제가 맡은 sub3 (점포 · 경쟁 강도)')
steps = [('수집·가공·적재', 'collectors/sub3/', 'collect → preprocess → load'),
         ('테이블 정의', 'alembic/\nversions/', 'SQL 리비전 추가'),
         ('백엔드 5계층', 'routers/\nservices/\nrepositories/', 'API와 집계, 프롬프트'),
         ('라우터 등록', 'main.py', '한 줄만 추가'),
         ('화면', 'pages/sub3.html\njs/sub3/', '차트 · AI 인사이트'),
         ('설계 기록', 'docs/…/sub3.md', '설계서 · 운영 가이드')]
sw, sg = 1.9, 0.15
for i, (h, p, d) in enumerate(steps):
    x = 0.6 + i * (sw + sg)
    circle(s, x + sw / 2 - 0.35, 2.05, 0.7, SUB['sub3'], str(i + 1), size=18)
    if i < 5:
        arrow(s, x + sw / 2 + 0.4, 2.4, x + sw + sg + sw / 2 - 0.4, 2.4, color=LIGHT_MUTED)
    rect(s, x, 3.0, sw, 2.4, fill=WHITE, line=BORDER)
    txt(s, x + 0.15, 3.15, sw - 0.3, 0.45, h, size=15, color=TEXT, bold=True)
    txt(s, x + 0.15, 3.65, sw - 0.3, 0.9, p, size=11, color=SUB['sub3'], font=MONO, line=1.05)
    txt(s, x + 0.15, 4.6, sw - 0.3, 0.7, d, size=12, color=MUTED)
rect(s, 0.6, 5.75, 12.15, 0.95, fill=NAVY)
txt(s, 0.9, 5.75, 11.6, 0.95, [[('규칙  ', {'bold': True, 'color': TEAL_LIGHT}),
                                ('main.py처럼 모두가 고치는 파일은 ', {}), ('한 줄씩만 추가', {'bold': True, 'color': ORANGE_LIGHT}),
                                ('  ·  이 흐름은 다섯 주제 모두 같음', {})]], size=16, color=WHITE, anchor='m')

# ═════════════ 12. 공용 DB 규칙 ═════════════
s = content_slide('04  프로젝트 구조', '공용 DB 한 대를 다섯 명이 함께 쓰는 법', '망가져도 리비전과 적재 스크립트로 처음부터 다시 만들 수 있게')
rules = [('스키마는 Alembic 리비전으로만', '누가 언제 무엇을 바꿨는지 이력이 남음'),
         ('적용된 리비전은 고치지 않고 새로 추가', '이미 적용한 DB와 어긋나지 않게'),
         ('load.py는 자기 주제 테이블만 비우고 채움', '다른 사람 데이터를 지우지 않게'),
         ('적재 뒤 행 수 · 합계를 원본과 대조', '잘못 적재를 바로 발견'),
         ('접속 정보는 루트 .env 하나에만, 커밋 금지', '보안, 서버를 옮겨도 한 줄만 변경')]
for i, (h, b) in enumerate(rules):
    y = 2.0 + i * 0.95
    rect(s, 0.6, y, 7.45, 0.82, fill=WHITE, line=BORDER)
    circle(s, 0.8, y + 0.19, 0.44, TEAL, str(i + 1), size=14)
    txt(s, 1.45, y + 0.06, 6.5, 0.4, h, size=15, color=TEXT, bold=True)
    txt(s, 1.45, y + 0.44, 6.5, 0.34, b, size=12, color=MUTED)
rect(s, 8.4, 2.0, 4.35, 4.62, fill=NAVY)
txt(s, 8.75, 2.25, 3.8, 0.4, 'sub3 상가정보 적재 검증', size=15, color=TEAL_LIGHT, bold=True)
txt(s, 8.75, 2.85, 3.8, 0.8, '58,688', size=44, color=WHITE, bold=True)
txt(s, 8.75, 3.65, 3.8, 0.4, '점포 수 (중복 제외)', size=12, color=LIGHT_MUTED)
txt(s, 8.75, 4.1, 3.8, 0.5, '+ 중복 412', size=22, color='DCE3EC')
txt(s, 8.75, 4.7, 3.8, 0.7, '= 원본 59,100', size=30, color=ORANGE_LIGHT, bold=True)
txt(s, 8.75, 5.55, 3.8, 0.8, '적재할 때마다 자동으로 맞춰 보고,\n다르면 적재를 멈춥니다', size=13, color=LIGHT_MUTED)

# ═════════════ 13. ERD 전체 ═════════════
s = content_slide('05  ERD', '테이블 16개, 중심에는 읍면동 코드표', '팀 공용 PostgreSQL 전체 관계도 (주제 12 + 공통 2 + 관리용 2)')
rect(s, 0.6, 1.95, 7.55, 4.9, fill=WHITE, line=BORDER, radius=0.03)
s.shapes.add_picture(str(TMP / 'erd.png'), Inches(0.7), Inches(2.05), height=Inches(4.7))
groups = [('공통', NAVY, '읍면동 코드표 43곳, AI 인사이트 저장'), ('sub1', SUB['sub1'], '카드 소비 48,598 · 방문객 3,483'),
          ('sub2', SUB['sub2'], '내비 860 · 외식 소비 190 · 외식물가 1,440'), ('sub3', SUB['sub3'], '기준월 1 · 업종 247 · 점포 수 6,101'),
          ('sub4', SUB['sub4'], '시간대 카드 11,306 · 공휴일 120'), ('sub5', SUB['sub5'], '물가지수 5 · 소비자동향 2,160')]
txt(s, 8.45, 1.95, 4.3, 0.35, '테이블 묶음 (행 수)', size=13, color=MUTED, bold=True)
for i, (k, col, d) in enumerate(groups):
    y = 2.35 + i * 0.52
    rect(s, 8.45, y + 0.07, 0.75, 0.34, fill=col, radius=0.3)
    txt(s, 8.45, y + 0.07, 0.75, 0.34, k, size=11, color=WHITE, bold=True, align='c', anchor='m')
    txt(s, 9.3, y, 3.5, 0.48, d, size=12, color=TEXT, anchor='m')
rect(s, 8.45, 5.55, 4.3, 1.3, fill=WHITE, line=BORDER)
line(s, 8.7, 5.9, 9.3, 5.9, color=NAVY, width=2)
txt(s, 9.45, 5.72, 3.2, 0.36, 'DB 외래키 제약 (4개 테이블 → 코드표)', size=12, color=TEXT, anchor='m')
line(s, 8.7, 6.45, 9.3, 6.45, color=ORANGE_TEXT, width=2, dash=True)
txt(s, 9.45, 6.27, 3.2, 0.36, '코드에서 읽어 결합 (sub2, sub5)', size=12, color=TEXT, anchor='m')

# ═════════════ 14. ERD 설계 포인트 ═════════════
s = content_slide('05  ERD', '다른 코드는 하나의 키로, 다른 주제는 읽기만', 'ERD 설계에서 정한 네 가지')
cards4 = [(0.6, 2.0), (6.8, 2.0), (0.6, 4.45), (6.8, 4.45)]
for x, y in cards4:
    rect(s, x, y, 5.95, 2.25, fill=WHITE, line=BORDER)
x, y = cards4[0]
txt(s, x + 0.3, y + 0.15, 5.4, 0.4, '① 읍면동 코드 통합', size=17, color=TEXT, bold=True)
src = [('sub1 BC카드', '플랫폼 7자리'), ('sub2 내비 도착', '플랫폼 8자리'), ('sub3 상가정보', '행정동 8자리'), ('sub1 SKT 방문객', '행정동 10자리')]
for i, (a, b) in enumerate(src):
    yy = y + 0.65 + i * 0.37
    txt(s, x + 0.3, yy, 3.0, 0.34, [[(a + '  ', {'bold': True}), (b, {'color': MUTED})]], size=12, color=TEXT, anchor='m')
    arrow(s, x + 3.3, yy + 0.17, x + 3.75, y + 1.4, color=LIGHT_MUTED, width=1)
rect(s, x + 3.8, y + 0.95, 1.9, 0.9, fill=NAVY, radius=0.12)
txt(s, x + 3.8, y + 0.95, 1.9, 0.9, ['행정동', '10자리'], size=15, color=WHITE, bold=True, align='c', anchor='m')
pts = [('② 주제 간 결합은 읽기 전용', 'sub2는 sub1 카드 · 방문객과 sub3 음식점 수를, sub5는 sub1 카드를 읽기만 합니다. 적재 · 수정은 그 테이블을 만든 주제만 → 책임이 분명'),
       ('③ 억지로 공통화하지 않음', '업종 분류는 카드 5개, 상가 소분류 247개, 음식점 세부 19개로 체계가 달라 주제별로 둠. 기간은 코드표 없이 YYYYMM · YYYY 문자열'),
       ('④ AI 인사이트도 DB에 저장', '팀 전체 1분 10회 한도 때문에 주제 × 조건 키 한 행으로 저장. prompt_hash가 같을 때만 다시 써서, 데이터 · 프롬프트가 바뀌면 자동으로 새로 생성')]
for (x, y), (h, b) in zip(cards4[1:], pts):
    txt(s, x + 0.3, y + 0.15, 5.4, 0.4, h, size=17, color=TEXT, bold=True)
    txt(s, x + 0.3, y + 0.65, 5.4, 1.5, b, size=15, color=MUTED, line=1.15)

# ───────────── 기존 최종발표 PPT·시연 캡처 이미지 ─────────────
import zipfile
ORIG = ROOT / 'docs/04_발표자료/제주소비인사이트_최종발표.pptx'
MEDIA = TMP / 'orig_media'
MEDIA.mkdir(exist_ok=True)
with zipfile.ZipFile(ORIG) as z:
    for n in ('image1', 'image4', 'image5', 'image6', 'image7', 'image9', 'image11', 'image13', 'image15'):
        (MEDIA / (n + '.png')).write_bytes(z.read('ppt/media/%s.png' % n))
DEMO = ROOT / 'docs/images/demo'


def pic_fit(slide, path, x, y, w, h, frame=True, pad=0.1):
    """상자(x,y,w,h) 안에 비율을 지켜 가운데 배치. frame=True면 흰 카드 위에."""
    if frame:
        rect(slide, x, y, w, h, fill=WHITE, line=BORDER, radius=0.04)
    iw, ih = Image.open(path).size
    bw, bh = w - 2 * pad, h - 2 * pad
    sc = min(bw / iw, bh / ih)
    pw, ph = iw * sc, ih * sc
    slide.shapes.add_picture(str(path), Inches(x + (w - pw) / 2), Inches(y + (h - ph) / 2), Inches(pw), Inches(ph))


def step_head(slide, x, y, no, text, col=TEAL):
    circle(slide, x, y, 0.5, col, str(no), size=15)
    txt(slide, x + 0.62, y, 4.0, 0.5, text, size=17, color=TEXT, bold=True, anchor='m')


# ═════════════ 15. LLM 연동 원칙 ═════════════
s = content_slide('06  LLM 연동 및 인사이트', '계산은 코드가, 문장은 AI가, 검증은 다시 코드가',
                  '원본 행이 아니라 집계값만 보내고, 돌아온 숫자는 다시 맞춰 봅니다')
rect(s, 0.6, 2.0, 6.0, 4.75, fill=NAVY)
txt(s, 0.9, 2.15, 5.4, 0.4, '프롬프트 구조 (build_prompt)', size=14, color=TEAL_LIGHT, bold=True)
prow = [('역할', '너는 제주 소비 데이터 분석가야', 'DCE3EC'), ('조건', '지역 · 기간 · 업종', 'DCE3EC'),
        ('집계 데이터', '숫자만, 원본 행은 없이', ORANGE_LIGHT), ('작성 규칙', '집계에 있는 숫자만 근거로', 'DCE3EC'),
        ('형식', 'JSON 하나로만 답해', TEAL_LIGHT)]
for i, (k, v, col) in enumerate(prow):
    y = 2.65 + i * 0.8
    rect(s, 0.85, y, 5.5, 0.66, fill=NAVY2, radius=0.12)
    txt(s, 1.05, y, 1.5, 0.66, k, size=13, color=LIGHT_MUTED, anchor='m')
    txt(s, 2.5, y, 3.8, 0.66, v, size=13, color=col, bold=(col != 'DCE3EC'), anchor='m')
prin = [('집계값만 보낸다', '차트와 AI가 같은 숫자를 본다 (calc_summary)', TEAL),
        ('3,800자를 넘지 않는다', 'AI 서버 한도 4,000자에 여유를 둔다', TEAL),
        ('숫자는 다시 맞춰 본다', 'verify.py: 다른 숫자가 든 문장은 빼고 보여 준다', ORANGE),
        ('대화는 통째로 보낸다', 'AI 서버는 대화를 기억하지 못하므로', TEAL)]
for i, (h, b, col) in enumerate(prin):
    y = 2.0 + i * 1.22
    rect(s, 6.9, y, 5.85, 1.05, fill='FFF4EC' if col == ORANGE else WHITE, line=BORDER)
    circle(s, 7.1, y + 0.27, 0.5, col, str(i + 1), size=15)
    txt(s, 7.8, y + 0.1, 4.8, 0.45, h, size=17, color=TEXT, bold=True)
    txt(s, 7.8, y + 0.55, 4.85, 0.4, b, size=13, color=MUTED)

# ═════════════ 16. 인사이트 생성 결과 ═════════════
s = content_slide('06  LLM 연동 및 인사이트', 'AI는 화면 속 숫자로만 말하고, 모르면 모른다고 한다',
                  '실제 AI가 만든 결과 (sub1 제주 전체, 2020.01~2026.09)')
pic_fit(s, MEDIA / 'image4.png', 0.6, 2.0, 4.0, 4.45)
pic_fit(s, MEDIA / 'image5.png', 4.8, 2.0, 4.0, 4.45)
txt(s, 0.6, 6.52, 4.0, 0.3, 'AI 인사이트 (자동 생성)', size=11, color=MUTED, align='c')
txt(s, 4.8, 6.52, 4.0, 0.3, 'AI에게 질문하기 (추천 질문)', size=11, color=MUTED, align='c')
res = [('요약', '흐름을 한 문장으로', TEAL), ('위험 요인', '데이터의 한계까지 짚음', 'DC2626'),
       ('실행 제안', '읍면동 이름으로 구체적으로', '2563EB'), ('질문 답변', '데이터에 없으면 「알 수 없다」', ORANGE_TEXT)]
for i, (h, b, col) in enumerate(res):
    y = 2.0 + i * 1.22
    rect(s, 9.05, y, 3.7, 1.05, fill=WHITE, line=BORDER)
    txt(s, 9.3, y + 0.1, 3.3, 0.45, h, size=18, color=col, bold=True)
    txt(s, 9.3, y + 0.55, 3.35, 0.4, b, size=13, color=MUTED)

# ═════════════ 17. 주제별 방식과 개선 ═════════════
s = content_slide('06  LLM 연동 및 인사이트', '같은 뼈대, 다섯 가지 관점', '실제 AI를 만난 뒤 프롬프트를 다듬고, 결과를 숫자로 확인했습니다')
rows = [['주제', '분석 관점', '인사이트 만드는 방식'],
        ['sub1', '방문객 유형 · 지역 · 업종', '1초 뒤 자동 · DB 저장'],
        ['sub2', '유입 대비 소비 · 외식물가', '1초 뒤 자동 · DB 저장'],
        ['sub3', '점포 수 · 쏠림 지수', '1초 뒤 자동 · DB 저장'],
        ['sub4', '시간대 · 연령대 · 공휴일', '1초 뒤 자동 · DB 저장'],
        ['sub5', '명목 · 물가 · 실질 소비', 'AI 없이 고정 요약']]
cc = {(r, 0): SUB_TEXT['sub%d' % r] for r in range(1, 6)}
table(s, 0.6, 2.0, 7.0, [1.0, 3.2, 2.8], rows, row_h=0.56, cell_colors=cc, bold_first_col=True)
rect(s, 0.6, 5.6, 7.0, 1.15, fill=TEAL_SOFT, line=TEAL)
txt(s, 0.85, 5.6, 6.6, 1.15, [[('대표 조건 81개', {'bold': True, 'color': TEAL}), ('는 하루 1회 배치로 미리 만들고,', {})],
                              [('나머지는 첫 요청 때 만들어 ', {}), ('common_insight', {'bold': True, 'color': TEAL}), ('에 저장', {})]],
    size=14, color=TEXT, anchor='m', line=1.15)
stats = [('4,692 → 2,630자', 'sub1 프롬프트를 절반 가까이 압축', TEAL),
         ('50% → 100%', 'sub3 JSON 해석 성공률', NAVY),
         ('0.17초', '같은 조건을 다시 열면, AI 호출 없이', ORANGE_TEXT)]
for i, (n, lab, col) in enumerate(stats):
    y = 2.0 + i * 1.62
    rect(s, 7.9, y, 4.85, 1.45, fill=WHITE, line=BORDER)
    txt(s, 8.2, y + 0.12, 4.4, 0.75, n, size=30, color=col, bold=True)
    txt(s, 8.2, y + 0.9, 4.4, 0.4, lab, size=13, color=MUTED)

# ═════════════ 18. 메인 화면 ═════════════
s = content_slide('07  대시보드 시연', '5초면 읽히는 제주 소비', '메인 화면: 다섯 주제의 핵심 숫자를 한 화면에')
pic_fit(s, MEDIA / 'image1.png', 0.6, 2.0, 7.7, 4.8)
rect(s, 8.6, 2.0, 4.15, 1.75, fill=NAVY)
txt(s, 8.9, 2.15, 3.6, 0.8, '5개 타일', size=32, color=WHITE, bold=True)
txt(s, 8.9, 2.95, 3.6, 0.5, '다섯 주제의 핵심 숫자', size=14, color=LIGHT_MUTED)
txt(s, 8.6, 4.05, 4.15, 0.4, '이렇게 봅니다', size=17, color=TEAL, bold=True)
for i, t in enumerate(['타일을 누르면 주제 화면으로', '요약 문장은 AI 없이 바로 표시', 'DB · AI 연결 상태를 헤더에 표시',
                       '3초 안에 응답이 없으면 연결 안내']):
    yy = 4.55 + i * 0.52
    circle(s, 8.65, yy + 0.13, 0.16, TEAL)
    txt(s, 8.95, yy, 3.8, 0.45, t, size=14, color=TEXT)

# ═════════════ 19. 주제 화면 다섯 개 ═════════════
s = content_slide('07  대시보드 시연', '화면 하나에 메시지 하나', '다섯 주제 화면이 각자 하나의 질문에 답합니다')
topics = [('sub1', '지역별 방문객 소비', 'image6', '+38.7%', '외국인 관광객 소비 증감 (2026)', '관광객 소비는 정체,\n외국인이 다시 키운다'),
          ('sub2', '도민 외식 · 유입', 'image7', '780억 원', '도민 외식 소비 (2026년 10월)', '많이 오는 동네가, 많이 쓰는 동네는 아니다'),
          ('sub3', '점포 · 경쟁 강도', 'image9', '5.41배', '용담2동 여행 · 렌터카 쏠림', '점포 수보다 「쏠림」이 경쟁을 말한다'),
          ('sub4', '시간대 · 연령대', 'image11', '28.2%', '저녁 시간대 소비 비중', '제주는 저녁에, 50대가 가장 많이 쓴다'),
          ('sub5', '물가지수 동향', 'image13', '-1.5%', '2024 실질 소비 (명목 +0.7%)', '더 쓴 걸까,\n더 비싸진 걸까')]
cw5, gap5 = 2.3, 0.1625
for i, (k, name, img, num, cap, msg) in enumerate(topics):
    x = 0.6 + i * (cw5 + gap5)
    rect(s, x, 2.0, cw5, 0.42, fill=SUB[k], radius=0.3)
    txt(s, x, 2.0, cw5, 0.42, [[(k + ' ', {'bold': True}), (name, {})]], size=12, color=WHITE, align='c', anchor='m')
    pic_fit(s, MEDIA / (img + '.png'), x, 2.55, cw5, 1.65, pad=0.08)
    txt(s, x + 0.05, 4.3, cw5 - 0.1, 0.6, num, size=26, color=SUB_TEXT[k], bold=True)
    txt(s, x + 0.05, 4.9, cw5 - 0.1, 0.5, cap, size=11, color=MUTED)
    rect(s, x, 5.45, cw5, 1.3, fill=WHITE, line=BORDER)
    txt(s, x + 0.15, 5.45, cw5 - 0.3, 1.3, msg, size=13, color=TEXT, bold=True, anchor='m', line=1.1)

# ═════════════ 20. 시연 ① 자동 인사이트 ═════════════
s = content_slide('07  대시보드 시연', '누르지 않아도, 인사이트가 먼저 도착한다', '시연 ①  메인 → sub1 화면 → 1초 뒤 자동 인사이트')
demo1 = [('타일 클릭', MEDIA / 'image15.png', TEAL), ('차트가 먼저, AI는 준비 중', DEMO / 'd1_insight_loading.png', TEAL),
         ('1초 뒤 자동 인사이트', DEMO / 'd2_insight_done.png', ORANGE)]
for i, (h, path, col) in enumerate(demo1):
    x = 0.6 + i * 4.15
    step_head(s, x, 1.95, i + 1, h, col)
    pic_fit(s, path, x, 2.6, 3.85, 4.15)
    if i < 2:
        arrow(s, x + 3.88, 4.65, x + 4.12, 4.65, color=MUTED, width=2)

# ═════════════ 21. 시연 ② 애월읍 ═════════════
s = content_slide('07  대시보드 시연', '「애월」 한 단어에, 차트도 AI도 함께 움직인다', '시연 ②  지역을 애월읍으로 바꾸고 AI에게 질문하기')
step_head(s, 0.6, 1.95, 4, '「애월」 검색')
pic_fit(s, DEMO / 'd3_region_search.png', 0.6, 2.5, 4.6, 2.05, pad=0.06)
step_head(s, 0.6, 4.7, 5, '금액이 애월읍으로')
pic_fit(s, DEMO / 'd4_aewol_top.png', 0.6, 5.25, 4.6, 1.5, pad=0.06)
step_head(s, 5.375, 1.95, 6, '애월읍 인사이트', ORANGE)
pic_fit(s, DEMO / 'd5_aewol_insight.png', 5.375, 2.5, 3.6, 4.25, pad=0.08)
step_head(s, 9.15, 1.95, 7, 'AI에게 질문', '2563EB')
pic_fit(s, DEMO / 'd6_aewol_chat.png', 9.15, 2.5, 3.6, 4.25, pad=0.08)

# ═════════════ 22. 공통 영역 ═════════════
s = content_slide('08  협업 · 품질', '다섯 명이 따로 겪은 문제를 공통 코드로', '주제로 나눈 단점(같은 문제 반복)을 공통 영역으로 풀었습니다')
rows = [['공통 모듈', '하는 일'],
        ['common/ai_client.py', 'AI 서버 호출 · 토큰, 실패를 모두 502로 변환'],
        ['common/prompt.py', '프롬프트 형식, 응답 JSON 파싱 (끊긴 답 복구)'],
        ['common/verify.py', 'AI 인사이트 숫자를 집계값과 대조, 다르면 문장 제외'],
        ['common/insight.py', '인사이트 DB 저장 · 재사용, 동시 요청 합치기'],
        ['common/chat.py', '「AI에게 질문하기」 다섯 주제 공통'],
        ['schemas/common.py', '입력 검증 · 오류 응답 공통화'],
        ['js/common/api.js', 'API 호출, 3초 안에 응답 없으면 연결 오류 안내']]
gt = table(s, 0.6, 2.0, 7.65, [2.65, 5.0], rows, row_h=0.56, size=13)
for r in range(1, 8):
    for run in gt.table.cell(r, 0).text_frame.paragraphs[0].runs:
        style_run(run, 12, NAVY, True, MONO)
for run in gt.table.cell(3, 1).text_frame.paragraphs[0].runs:
    run.font.bold = True
    run.font.color.rgb = rgb(ORANGE_TEXT)
flow = [('한 주제가 먼저 해결', '예: 프롬프트 4,000자 초과'), ('common/으로 올림', '공통 함수 · 공통 테스트'), ('다섯 주제에 적용', '같은 문제 반복 방지')]
for i, (h, b) in enumerate(flow):
    y = 2.0 + i * 1.6
    rect(s, 8.65, y, 4.1, 1.1, fill=[TEAL, NAVY, ORANGE_TEXT][i])
    txt(s, 8.9, y, 3.7, 1.1, [[(h, {'bold': True, 'size': 17})], b], size=13, color=WHITE, anchor='m')
    if i < 2:
        arrow(s, 10.7, y + 1.13, 10.7, y + 1.57, color=MUTED, width=2)

# ═════════════ 23. 협업 ═════════════
s = content_slide('08  협업 · 품질', '문서 하나, 브랜치 다섯, PR 51건', '2026.12.08 ~ 12.23, 다섯 명이 같은 규칙을 보고 일했습니다')
for i, (num, lab) in enumerate([('550', '커밋'), ('51', '병합된 PR'), ('1', '팀 규칙 기준 문서 (CLAUDE.md)')]):
    x = 0.6 + i * 4.15
    rect(s, x, 2.0, 3.85, 1.45, fill=WHITE, line=BORDER)
    txt(s, x + 0.3, 2.05, 3.4, 0.85, num, size=40, color=TEAL if i < 2 else ORANGE_TEXT, bold=True)
    txt(s, x + 0.3, 2.9, 3.4, 0.4, lab, size=13, color=MUTED)
fl = ['담당자 브랜치', 'PR 작성', '리뷰 · 충돌 해결', 'main 병합', 'pull · 마이그레이션']
fw, fg = 2.15, 0.35
for i, f in enumerate(fl):
    x = 0.6 + i * (fw + fg)
    rect(s, x, 3.8, fw, 0.75, fill=NAVY if i != 3 else TEAL, radius=0.2)
    txt(s, x, 3.8, fw, 0.75, f, size=13, color=WHITE, bold=True, align='c', anchor='m')
    if i < 4:
        arrow(s, x + fw + 0.03, 4.175, x + fw + fg - 0.03, 4.175, color=MUTED)
txt(s, 0.6, 4.6, 12.15, 0.3, '↺ 반복', size=11, color=MUTED, align='r')
prac = [('CLAUDE.md 단일 기준', '주제 상태 · 데이터 출처 · 폴더 구조 · 코딩 규칙 · 팀 결정을 한 문서에 기록하고 바뀔 때마다 갱신'),
        ('확인 필요 목록', '확정되지 않은 것은 ⚠️로 표시해 사실로 가정하지 않음, 결정되면 ✅'),
        ('팀 결정 기록', 'QA에서 나온 판단 문제는 선택지 · 추천안을 정리해 결정하고 문서에 반영')]
for i, (h, b) in enumerate(prac):
    x = 0.6 + i * 4.15
    rect(s, x, 5.0, 3.85, 1.75, fill=WHITE, line=BORDER)
    txt(s, x + 0.25, 5.12, 3.4, 0.4, h, size=15, color=TEXT, bold=True)
    txt(s, x + 0.25, 5.55, 3.4, 1.15, b, size=14, color=MUTED, line=1.1)

# ═════════════ 24. 품질 ═════════════
s = content_slide('08  협업 · 품질', '테스트 474개, 문제 58건을 기록했다', '네 단계로 품질을 확인하고, 겪은 문제는 모두 보고서로 남겼습니다')
qs = [('474', '백엔드 테스트', 'AI는 가짜 응답, 모두 통과'), ('QA', '명세 기반 테스트', 'SPEC 규칙 → 가짜 DB 테스트'),
      ('변이', '변이 테스트', '코드를 일부러 망가뜨려 잡는지 확인'), ('AI', '실제 AI 검수', '같은 질문 반복, 숫자 오류 확인')]
for i, (n, h, b) in enumerate(qs):
    y = 2.0 + i * 1.18
    rect(s, 0.6, y, 5.7, 1.0, fill=WHITE, line=BORDER)
    txt(s, 0.8, y, 1.3, 1.0, n, size=24 if len(n) > 2 else 22, color=TEAL, bold=True, anchor='m')
    txt(s, 2.15, y + 0.12, 4.0, 0.4, h, size=15, color=TEXT, bold=True)
    txt(s, 2.15, y + 0.52, 4.0, 0.36, b, size=12, color=MUTED)
rect(s, 6.6, 2.0, 6.15, 3.4, fill=WHITE, line=BORDER)
cd = CategoryChartData()
cd.categories = ['화면', 'API · 테스트', '데이터 수집 · 적재', '환경 · 접속', 'AI 연동']
cd.add_series('건수', (8, 8, 10, 10, 22))
gf = s.shapes.add_chart(XL_CHART_TYPE.BAR_CLUSTERED, Inches(6.75), Inches(2.5), Inches(5.85), Inches(2.8), cd)
ch = gf.chart
ch.has_legend = False
ch.has_title = False
ch.font.size = Pt(12)
ch.font.name = FONT
ch.font.color.rgb = rgb(MUTED)
plot = ch.plots[0]
plot.gap_width = 60
plot.has_data_labels = True
plot.data_labels.position = XL_LABEL_POSITION.OUTSIDE_END
plot.data_labels.font.size = Pt(12)
plot.data_labels.font.bold = True
plot.data_labels.font.color.rgb = rgb(TEXT)
ser = plot.series[0]
ser.format.fill.solid()
ser.format.fill.fore_color.rgb = rgb(LIGHT_MUTED)
pt = ser.points[4]
pt.format.fill.solid()
pt.format.fill.fore_color.rgb = rgb(ORANGE)
va = ch.value_axis
va.visible = False
va.has_major_gridlines = False
va.maximum_scale = 26
ca = ch.category_axis
ca.format.line.color.rgb = rgb(BORDER)
ca.tick_labels.font.size = Pt(12)
txt(s, 6.85, 2.1, 5.7, 0.35, [[('트러블슈팅 58건', {'bold': True, 'color': TEXT}), ('  (해결 56)', {})]], size=14, color=MUTED)
for i, (h, b) in enumerate([('실제 AI는 목업과 다르다', '길이 한도 · 응답 끊김 · 내용 필터는 가짜 응답으로 안 잡힘'),
                            ('먼저 찾은 해결책은 공통으로', '프롬프트 길이는 다섯 주제가 모두 따로 고쳤음')]):
    x = 6.6 + i * 3.15
    rect(s, x, 5.6, 3.0, 1.18, fill=NAVY)
    txt(s, x + 0.2, 5.6, 2.65, 1.18, [[(h, {'bold': True, 'color': ORANGE_LIGHT, 'size': 14})], b], size=12, color='DCE3EC', line=1.1, anchor='m')

# ═════════════ 25~27. 트러블슈팅 사례 ═════════════
def trouble_slide(sub_label, title, subtitle, prob, cause, fix, result_big, result_small, prevent):
    s = content_slide('09  트러블슈팅 사례 · ' + sub_label, title, subtitle)
    for i, (lab, col, items) in enumerate([('문제', 'DC2626', prob), ('원인', 'CA8A04', cause), ('해결', TEAL, fix)]):
        x = 0.6 + i * 4.15
        rect(s, x, 2.0, 3.85, 2.45, fill=WHITE, line=BORDER)
        rect(s, x + 0.3, 2.2, 1.1, 0.42, fill=col, radius=0.5)
        txt(s, x + 0.3, 2.2, 1.1, 0.42, lab, size=13, color=WHITE, bold=True, align='c', anchor='m')
        for j, it in enumerate(items):
            yy = 2.85 + j * 0.5
            circle(s, x + 0.35, yy + 0.12, 0.1, MUTED)
            txt(s, x + 0.58, yy, 3.15, 0.48, it, size=15, color=TEXT)
        if i < 2:
            arrow(s, x + 3.88, 3.22, x + 4.12, 3.22, color=MUTED, width=2)
    rect(s, 0.6, 4.7, 7.7, 2.05, fill=NAVY)
    txt(s, 0.9, 4.85, 3, 0.35, '결과', size=13, color=TEAL_LIGHT, bold=True)
    txt(s, 0.9, 5.2, 7.2, 0.85, result_big, size=34, color=WHITE, bold=True)
    txt(s, 0.9, 6.1, 7.2, 0.5, result_small, size=14, color=LIGHT_MUTED)
    rect(s, 8.55, 4.7, 4.2, 2.05, fill=TEAL_SOFT, line=TEAL)
    txt(s, 8.85, 4.85, 3.7, 0.35, '다시 겪지 않으려면', size=13, color=TEAL, bold=True)
    txt(s, 8.85, 5.25, 3.7, 1.35, prevent, size=19, color=TEXT, bold=True, line=1.15)
    return s


trouble_slide('사례 1', '4,000자의 벽: 줄이고, 압축하고, 이름을 붙였다', '프롬프트 길이 한도 · 다섯 주제 모두 겪음 (S1-11, S2-07, S3-03, S4-03, S5-11)',
              ['인사이트가 전부 502', '줄이니 답이 잘려 JSON 깨짐'],
              ['AI 서버 한도 4,000자', 'sub1 4,692자', 'sub2 약 12,000자'],
              ['집계값을 한 줄로 압축', '답변 분량을 지정', '항목 이름에 기준 표시'],
              '4,692 → 2,630자', '실제 AI 3건 모두 성공 · 팀 공통 3,800자 상한 규칙으로',
              '목업이 아닌\n진짜 한도를 먼저 확인')
trouble_slide('사례 2', '1분 10회의 벽: 기다리고, 한 번만, 기억한다', 'AI 호출 한도 · 네 주제가 각각 겪음 (S1-12, S2-10, S4-04, S5-12)',
              ['칩 몇 번에 429', '팀원 화면까지 막힐 위험'],
              ['토큰 하나를 5명이 나눠 씀', '조건마다 AI를 새로 부름'],
              ['1초 기다려 마지막 조건 한 번', '같은 조건은 DB에 저장', '대표 조건은 하루 1회 배치'],
              '재방문 0.17초', '버튼 없이 자동 표시 + 저장된 조건은 AI 호출 없이 응답',
              '호출 비용을 먼저 재고\n설계한다')
trouble_slide('사례 2', '질문하기만 400: 공통 문구 한 줄의 무게', '공통 영역 · 다섯 주제 질문하기가 동시에 실패 (S4-06)',
              ['질문하기만 502로 실패', '1,777자, 길이 문제 아님'],
              ['공통 chat.py의 한 줄', 'AI 서버 내용 필터가 거절'],
              ['문구 표현을 바꿔 다시 작성', '실제 서버로 3회 비교 시험', '주석에 「바꾸면 1회 시험」'],
              '다섯 주제 모두 200', 'sub2~sub5 질문하기 4.4~6.4초 응답 확인 (12/23)',
              '공통 문구를 바꾸면\n실제 AI로 1회 시험')

# ═════════════ 28. 회고 ═════════════
s = dark_slide()
txt(s, 0.8, 0.55, 8, 0.35, '10  회고', size=14, color=TEAL_LIGHT, bold=True)
txt(s, 0.8, 0.85, 11.8, 0.8, '한 사람이 끝까지 해 보니', size=30, color=WHITE, bold=True)
good = ['다섯 명 모두 수집 → 화면 → AI 전 과정을 경험', '계층 × 주제 폴더 구조로 충돌이 적었음',
        '읍면동 코드 통합으로 주제 간 결합 분석이 가능', 'CLAUDE.md로 규칙과 결정을 한곳에서 공유']
bad = ['공통 문제를 늦게 발견해 같은 수정을 여러 번', '한 시점 · 연 단위 데이터라 추이 분석에 한계',
       'AI 호출 한도 대비 저장 구조를 뒤늦게 추가', '공통 기반을 더 일찍 확정했으면 좋았음']
for i, (head, col, lst) in enumerate([('잘된 점', TEAL_LIGHT, good), ('아쉬운 점', ORANGE_LIGHT, bad)]):
    x = 0.8 + i * 6.0
    rect(s, x, 1.95, 5.75, 3.85, fill=NAVY2)
    txt(s, x + 0.35, 2.15, 5.0, 0.5, head, size=20, color=col, bold=True)
    for j, t in enumerate(lst):
        yy = 2.85 + j * 0.72
        circle(s, x + 0.38, yy + 0.1, 0.14, col)
        txt(s, x + 0.7, yy, 4.85, 0.6, t, size=15, color=WHITE, anchor='t')
rect(s, 0.8, 6.05, 11.75, 0.75, fill=TEAL, radius=0.2)
txt(s, 1.1, 6.05, 11.2, 0.75, [[('다시 한다면  ', {'bold': True}), ('공통 기반과 공통 규칙을 첫 주에 확정하고, 먼저 찾은 해결책은 바로 공통으로 올리겠습니다', {})]],
    size=15, color=WHITE, anchor='m')

# ═════════════ 29. 마무리 ═════════════
s = dark_slide()
txt(s, 0.8, 1.9, 11.7, 0.4, '3팀 프로젝트 발표', size=16, color=TEAL_LIGHT, bold=True)
txt(s, 0.8, 2.45, 11.7, 1.9, ['데이터를 찾는 것부터 화면에 보이기까지,', '다섯 명이 한 번씩 끝까지 가 봤습니다'],
    size=34, color=WHITE, bold=True, line=1.15)
txt(s, 0.8, 4.55, 11.7, 0.6, '감사합니다 · Q&A', size=24, color=ORANGE_LIGHT, bold=True)
for i, (k, v) in enumerate([('sub1', '윤보라'), ('sub2', '송지영'), ('sub3', '김경훈'), ('sub4', '김현빈'), ('sub5', '양수연')]):
    x = 0.8 + i * 1.75
    circle(s, x, 5.69, 0.18, SUB[k])
    txt(s, x + 0.28, 5.62, 1.4, 0.4, [[(k + ' ', {'bold': True, 'color': WHITE}), (v, {})]], size=13, color='DCE3EC')

# ───────────── 노트 넣기, 저장 ─────────────
for i, slide in enumerate(prs.slides, start=1):
    if i in NOTES:
        slide.notes_slide.notes_text_frame.text = NOTES[i]
    else:
        print('노트 없음:', i)
prs.save(OUT)
print('saved', OUT, len(prs.slides), 'slides')


# ── 글꼴: 제주소비인사이트_최종발표.pptx와 같은 나눔스퀘어라운드로 바꾸고, 그 파일에 내장된 글꼴을 옮겨 넣는다 ──
# 굵기는 그 파일처럼 글꼴 이름으로 고른다: 굵고 17pt 이상 ExtraBold, 굵은 나머지 Bold, 보통 Regular
import re as _re
import shutil as _shutil
import tempfile as _tempfile

REF = ROOT / 'docs' / '04_발표자료' / '제주소비인사이트_최종발표.pptx'
NANUM = {'r': 'NanumSquareRound Regular', 'b': 'NanumSquareRound Bold', 'x': 'NanumSquareRound ExtraBold'}


def _swap_font(xml):
    def rpr(m):
        tag = m.group(0)
        if FONT not in tag:
            return tag
        head = _re.match(r'<a:(?:rPr|defRPr|endParaRPr)\b[^>]*>', tag).group(0)
        bold = ' b="1"' in head
        sz = _re.search(r' sz="(\d+)"', head)
        size = int(sz.group(1)) if sz else 1400
        fam = NANUM['x'] if bold and size >= 1700 else NANUM['b'] if bold else NANUM['r']
        # 기존 PPT처럼 b 속성은 두지 않는다 (글꼴이 설치된 PC에서 ExtraBold에 굵게가 겹치지 않게)
        new_head = head.replace(' b="1"', '').replace(' b="0"', '')
        return new_head + tag[len(head):].replace(FONT, fam)
    return _re.sub(r'<a:(rPr|defRPr|endParaRPr)\b[^>]*?(?:/>|>.*?</a:\1>)', rpr, xml, flags=_re.S)


def embed_nanum(path):
    ref = zipfile.ZipFile(REF)
    ref_rels = ref.read('ppt/_rels/presentation.xml.rels').decode('utf-8')
    ref_pres = ref.read('ppt/presentation.xml').decode('utf-8')
    fonts = []  # (typeface, kind, target)
    for m in _re.finditer(r'<p:embeddedFont><p:font typeface="([^"]+)"[^>]*/><p:(regular|bold) r:id="(rId\d+)"/>', ref_pres):
        target = _re.search(r'Id="%s"[^>]*Target="([^"]+)"' % m.group(3), ref_rels).group(1)
        fonts.append((m.group(1), m.group(2), target))
    tmp = Path(_tempfile.mkdtemp()) / 'deck.pptx'
    with zipfile.ZipFile(path) as src, zipfile.ZipFile(tmp, 'w', zipfile.ZIP_DEFLATED) as dst:
        for item in src.infolist():
            data = src.read(item.filename)
            name = item.filename
            if name.endswith('.xml') and (name.startswith('ppt/slides/') or name.startswith('ppt/charts/')):
                data = _swap_font(data.decode('utf-8')).encode('utf-8')
            elif name == '[Content_Types].xml':
                x = data.decode('utf-8')
                if 'Extension="fntdata"' not in x:
                    x = x.replace('<Default ', '<Default Extension="fntdata" ContentType="application/x-fontdata"/><Default ', 1)
                data = x.encode('utf-8')
            elif name == 'ppt/_rels/presentation.xml.rels':
                x = data.decode('utf-8')
                rels = ''.join('<Relationship Id="rIdFont%d" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/font" Target="%s"/>' % (i, t)
                               for i, (_, _, t) in enumerate(fonts, 1))
                data = x.replace('</Relationships>', rels + '</Relationships>').encode('utf-8')
            elif name == 'ppt/presentation.xml':
                x = data.decode('utf-8')
                lst = ''.join('<p:embeddedFont><p:font typeface="%s" pitchFamily="50" charset="-127"/><p:%s r:id="rIdFont%d"/></p:embeddedFont>' % (f, k, i)
                              for i, (f, k, _) in enumerate(fonts, 1))
                x = _re.sub(r'(<p:notesSz[^>]*/>)', r'\1<p:embeddedFontLst>%s</p:embeddedFontLst>' % lst, x, count=1)
                x = x.replace('<p:presentation ', '<p:presentation embedTrueTypeFonts="1" ', 1)
                data = x.encode('utf-8')
            dst.writestr(item, data)
        for _, _, t in fonts:
            dst.writestr('ppt/' + t, ref.read('ppt/' + t))
    _shutil.move(str(tmp), str(path))
    print('fonts embedded:', [f for f, _, _ in fonts])


embed_nanum(OUT)
