"""WF-001 internal drawing review prerequisite. Never a production approval."""
import csv
import hashlib
import unicodedata
import re
from pathlib import Path

PIN = 'drawing-review.pin'
CAD = {'.slddrw','.sldasm','.sldprt','.dwg','.dxf','.step','.stp','.iges','.igs','.brep','.fcstd'}
CAM = {'.nc','.tap','.gcode','.cnc','.apt','.eia','.nci','.mpf','.h','.min','.prg'}
# One vocabulary for incoming work, filenames and archive members. Match
# tool families and deliverable kinds, rather than individual file labels.
# Keep these patterns local: WF-010 loads artifact() via runpy without
# installing the rest of WF-001. Scope the kinds to manufacturing objects.
PROCESS_FAMILY = (r'加工|工艺|工序|制程|切削|装夹|夹持|夹具|工装|刀具|刀柄|刀杆|'
                  r'机床|数控|(?<![a-z])(?:CNC|NC|CAM)(?![a-z])|走刀|进给|毛坯|车削|铣削|磨削|钻削|镗削')
DOCUMENT = (r'作业指导书|指导书|工艺|工序|流程|程序|代码|指令|数据|文件|包|'
            r'参数|用量|要求|规范|规程|卡|清单|明细|表|图|设计|方案|规划|计划|'
            r'编制|路径|路线|轨迹|说明|策略|手册|步骤|顺序|条件|设置|配置')
OBJECT = (r'(?:'+PROCESS_FAMILY+r')[\s_-]*'
          r'(?:(?:预调|调校|装配|选型|参数|明细|定位|安装|布置|作业|加工|工艺|工序|'
          r'装备|控制|系统|设备|组件|工具|辅助|工位|调试|专用|通用)[\s_-]*){0,3}'
          r'(?:'+DOCUMENT+r')')
OUTPUT = re.compile(
    OBJECT+r'|作业指导书|刀路|刀轨|刀位(?:文件)?|'
    r'G[\s_-]*(?:程序|代码|文件|数据|指令|轨迹|路径|code)|'
    r'(?<![a-z])(?:CAM|CNC)(?![a-z])|tool[\s_-]*path|process plan|machining package|车削|铣削|'
    r'后置?处理(?:器|程序)?',re.I)
ACTION = re.compile(r'准备|起草|草拟|拟定|拟订|编拟|提出|给出|开始|执行|开展|推进|制定|转入|下发|编制|编写|做|生成|安排|进入|输出|完成|提供|规划|制作|启动|进行|编排|转到|转向|实施|直接|需要|要(?!求)|需|改为|改成')
READ = re.compile(r'^(?:本次|本轮|这次)?请?(?:仅|只)?(?:需|需要|要)?(?:追溯|查阅|查看|浏览|参阅|翻阅|阅读|阅览|查读|调阅|只读|复查旧|核对旧|解释|什么是)')
BAN = re.compile(r'^(?:本次|本轮|这次|先|暂|暂且)?'
                 r'(?:请勿|请禁止|请暂停|切勿|切莫|严禁|暂停|停止|暂不|禁止|'
                 r'请?(?:不要|不得|不准|不允许|无需|不必|不用|无须|未要求|不需要|不打算|不准备|不计划|'
                 r'不(?=做|生成|启动|开始|直接|安排|执行|进行|输出|加工|编制|制作|开展)))')
RESUME = re.compile(
    r'(?:只|仅)(?=(?:需|要|请)?(?:'+ACTION.pattern+r'|加工|'+OUTPUT.pattern+r'))|'
    r'(?:之后|以后|随后|后|转而|而|改为|改成|仍然|仍需|然后|接着|另请|请|但|并且|并|仍|再|同时|转为|转做)'
    r'\s*(?=(?:请)?(?:只|仅)?(?:'+ACTION.pattern+r'|加工|'+OUTPUT.pattern+r'))|'
    r'\s+(?=(?:请)?(?:只|仅)?(?:'+ACTION.pattern+r'|加工))',re.I)
FILES = 'id kind path sha256 author revision live'
ROUND = 'id revision manifest reviewer unresolved report'
def require(ok, reason):
    if not ok:
        raise ValueError('DRAWING_REVIEW_REQUIRED '+reason)


# A list item inherits the prefix only if its *entire* text is a noun.
# Never mask instructions such as "CNC加工后生成刀路".
LIST_NOUN = re.compile(r'(?:旧|既有|历史)?(?:生产|试制|生产试制|实物加工|批量生产|投产|量产|制造|'
                       r'(?:CNC|CAM|数控)\s*加工|'+PROCESS_FAMILY+'|'+OUTPUT.pattern+')',re.I)


def _ban_lists(text):
    parts = re.split(r'([，,。；;！!？?\n])', text)
    for i in range(0, len(parts), 2):
        items = parts[i].split('、')
        first = items[0].strip()
        ban = BAN.match(first)
        read = READ.match(first)
        if not ban and not read:
            continue
        # An intervening instruction ends the original scope before the list.
        if (ban and RESUME.search(first,ban.end()+1)) or (read and read_order(first,read)):
            continue
        for j in range(1, len(items)):
            word = items[j].strip()
            if ban and LIST_NOUN.fullmatch(word):
                items[j] = '禁止' + word
            elif read and OUTPUT.fullmatch(word) and not re.fullmatch(PROCESS_FAMILY,word,re.I):
                items[j] = '只读' + word
            elif ACTION.search(word) or re.search(r'核|审|查|验|但|仍|另|改为|继续|之后|接着|加工',word):
                break
            # A neutral item keeps its original text without ending the list.
        parts[i] = '、'.join(items)
    return ''.join(parts)


# After a connector the second object may be commissioned with an
# unfamiliar verb. Preserve it unless the follow-up is itself read-only.
FOLLOW_UP = re.compile(r'然后|随后|之后|另外|另行|并且|同时|接着|转而|并|后|再|另|与|及|和|仍|请')
CHECK_ORDER = re.compile(r'请?\s*(?:查|核对|复核|核查|加工|评估|规划|检查|审查|校核|验证|选型)')


def read_order(part,prefix):
    rest=part[prefix.end():]
    action=ACTION.search(rest)
    for join in FOLLOW_UP.finditer(rest):
        if action and action.start() < join.start():
            return action
        tail=rest[join.end():].lstrip()
        if READ.match(tail) or BAN.match(tail):
            continue
        if CHECK_ORDER.match(tail) or OUTPUT.search(tail) or re.search(PROCESS_FAMILY,tail,re.I):
            return join
    return action


# Match a whole editorial clause, never a substring. The document may
# precede or follow the operations. No free text is allowed between them.
LANGUAGE = r'(?:中文|英文|汉语|英语|俄语|俄文|法语|法文|德语|德文|日语|日文|韩语|韩文|西班牙语|葡萄牙语|意大利语|[中英俄法德日韩]文版)'
EDIT_VERB = (r'(?:翻译|翻(?=[成为到])|译(?=[成为到]))(?:[成为到]'+LANGUAGE+r')?|'
             r'排版|(?:按(?:照)?(?:编号|序号|图号|名称|日期|顺序|页码|版本|文件名)(?:升序|降序)?)?排序|'
             r'(?:原样)?(?:保留|保持)(?:原有|原)?(?:格式|排版|版式|图号)')
EDIT_OPS = r'(?:'+EDIT_VERB+r')(?:(?:并且|并|和|及|再|后|同时|然后)(?:'+EDIT_VERB+r'))*'
# A translation may select part of an existing document (including a
# nested part such as a cell in a table). Selectors never consume verbs.
SOURCE_LANGUAGE = r'(?:从|由|自)'+LANGUAGE
DOC_PART = (r'表格|表头|表内文字|图表|单元格|列名|行名|字段|数据项|条目|'
            r'内容|正文|文字|文本|段落|标题|小标题|说明|备注|注释|批注|'
            r'脚注|附注|注解|标注|图注|图例|标签|格式|章节|目录|附录|页眉|页脚')
# Read scope tokens from left to right. Quantities can precede or follow
# the selected unit, and adjacent spans may share a unit (第2、3页).
NUMBER = r'[0-9零〇一二三四五六七八九十百千两几]+'
UNIT = r'(?:页|段|章|节|行|列|栏|条|项|句|张|个|份|处|块|款|组|幅)'
LOCATION = r'里面|当中|其中|之中|之内|上面|内部|之上|下列|以下|以上|[中内里上的]'
QUANTITY = (r'全部|所有|全篇|全文|整份|整篇|整段|完整|部分|某些|某个|若干|少量|一些|'
            r'指定|选中|选定|所选|各|每|前面|后面|最前|最后|倒数|[第前后首尾头末下半]')
JOIN = r'以及|还有|并且|和|与|及|、|至|到|[-~—]'
# Language, field identifiers and quantifiers may also occur inside
# the selection. Never absorb a manufacturing verb as free-form text.
DOC_FIELD = (r'(?:(?:零件|部件|物料|图纸|文档|项目|产品|行|列|表格|文件|零部件|章节|版本)'
             r'(?:编号|序号|代号|名称|标识|编码|型号|图号|代码)|'
             r'(?:图|表|页|序|版|编|行|列|章|节)(?:号|题|码|名)|'
             r'注脚|图签|题注|图例|图框|标题栏|表尾|表注|页注|表题|图题|符号|'
             r'编号|序号|名称|单位|标识|代号|字样|术语|字符|缩写|译文|原文)')
# Title-block and table fields are references only inside the existing
# document grammar. A new engineering verb still ends the match.
DRAWING_FIELD = (r'(?:(?:图样|文件|材料|材质|零件|部件|版本|更改|修订|合同|标准|批次)'
                 r'(?:编号|代号|牌号|标记|名称|型号|规格|号)|'
                 r'(?:技术|表面处理|热处理|检验|质量|装配|包装|焊接)(?:要求|说明)|'
                 r'(?:尺寸|位置|形位|几何|一般|未注|配合)(?:公差|偏差)|'
                 r'(?:编制|绘制|设计|制图|审核|批准|修订|发布|签发|生效)(?:日期|人|者)|'
                 r'表面粗糙度|材料|材质|规格|重量|质量|数量|净重|毛重|单重|总重|'
                 r'比例|日期|图幅|图样|阶段|版次|版本|签名|签字|责任人|更改记录)')
DISTRIBUTIVE = r'全都|全数|悉数|通通|统统|一并|均|都|整个|所有的|全部的|每一处'
SCOPE_TOKEN = re.compile('|'.join((LANGUAGE, DRAWING_FIELD, DOC_FIELD, DOC_PART, DISTRIBUTIVE,
                                   LOCATION, QUANTITY, NUMBER, UNIT, JOIN)))
EDIT_START = re.compile(
    r'(?:本次|本轮|这次)?(?:请|帮我)?(?:仅|只)?(?:需要|需|要)?(?:把|将)?'
    r'(?P<before>'+EDIT_OPS+r')?(?:旧|既有|现有|原有|原|历史|这份|该)?'
    r'(?:'+LANGUAGE+r'版?的?)?(?:'+OUTPUT.pattern+r')(?:清单|列表|文档|文件|目录)?',re.I)
EDIT_END = re.compile(r'(?:'+SOURCE_LANGUAGE+r')?'+EDIT_OPS,re.I)
EDIT_COMPLEMENT = re.compile(
    r'(?:[成为到]'+LANGUAGE+r')?(?:(?:并且|并|和|及|再|后|同时|然后)?'+EDIT_OPS+r')?',re.I)


def editing_only(part):
    """Accept only known document references and editorial actions."""
    text=re.sub(r'\s+', '', part)
    start=EDIT_START.match(text)
    if not start:
        return False
    pos=start.end()
    while True:
        if start['before'] and EDIT_COMPLEMENT.fullmatch(text,pos):
            return True
        if EDIT_END.fullmatch(text,pos):
            return True
        token=SCOPE_TOKEN.match(text,pos)
        if not token:
            return False
        pos=token.end()


def non_editorial(text):
    # Test the entire clause before treating a list separator as a new task.
    # A trailing manufacturing order prevents exemption of the whole clause.
    for clause in re.split(r'[。;,!?:/\n]',text):
        if editing_only(clause):
            continue
        for part in clause.split('、'):
            if part.strip() and not editing_only(part):
                yield part.strip()


def active_clauses(text):
    """A ban covers coordinated objects, but not a subsequent instruction."""
    text = _ban_lists(unicodedata.normalize('NFKC',text))
    for part in non_editorial(text):
        negative=BAN.match(part)
        if negative:
            resume=RESUME.search(part,negative.end()+1)
            if not resume:continue
            part=part[resume.end():].strip()
        # Ignore only the read-only prefix. Retain subsequent commissions.
        prefix=READ.match(part)
        if prefix:
            next_order=read_order(part,prefix)
            if not next_order:continue
            part=part[prefix.end()+next_order.start():]
        if part:yield part


def manufacturing(text, inputs=()):
    text = '，'.join(active_clauses(text))
    text='，'.join(c for c in re.split(r'[、，,。；;\n]',text)
                  if not re.fullmatch(r'\s*(?:既有|旧|历史)(?:工艺|工序卡|工艺卡|CAM)仅供追溯\s*',c,re.I))
    try:
        from manufacturing_review import applicable
    except ImportError:
        return False
    try:
        from process_planning import intent,selection_intent
        return applicable(intent(text),inputs) or selection_intent(text)
    except ImportError:
        return applicable(text,inputs)


# A filename can contain a model or a compound qualifier unknown to the
# request parser. Do not reuse this broader fallback for prose or cross paths.
COMPOUND_FILE = re.compile(r'(?:'+PROCESS_FAMILY+r')[\w \-]{1,24}(?:'+DOCUMENT+r')',re.I)


# Only explicit support documents can be exempt. Do not skip all .md
# files in a CAM folder or excuse a program renamed with a notes suffix.
REFERENCE_DOC = re.compile(r'README|(?:阅读|阅览|使用|目录|文件|归档|版本)说明',re.I)
# Parse title as equipment + one or more support topics + document
# type. Keep the allowed topics separate from controlled work names.
TOPIC = (r'(?:使用|培训|技术|精度|保养|维护|维修|采购|库存|操作|检验|检查|检测|安全生产|安全|'
         r'介绍|简介|概述|概况|入门|日常|定期|例行|点检|巡检|管理|清洁|清理|'
         r'保管|存放|运输|安装|调试|保修|故障|排查|排除|应急|防护|注意事项)')
# Reader and purpose are independent; a user manual need not repeat
# its purpose, while "操作人员的安全使用指南" supplies both.
TOPIC_LINK = r'(?:以及|与|及|和|、|暨|&|的)'
TOPICS = TOPIC+r'(?:'+TOPIC_LINK+r'?'+TOPIC+r')*'
# Departments or roles can be coordinated before a shared reader noun.
READER = (r'(?:用户|使用者|操作者|管理员|员工|职工|学员|人员|学徒|技师|工程师|'
          r'(?:操作|使用|维修|维护|技术|管理|检验|作业)(?:人员|员|工|者))')
AUDIENCE = (r'(?:新入职|新进|新|普通|最终|一般|专业|高级|初级|一线|现场)?'
            r'(?:'+TOPICS+r')?'+READER)
PURPOSE = (r'(?:'+AUDIENCE+r'(?:的?(?:'+TOPICS+r'))?|'+TOPICS+r')'
           r'(?:说明书?|手册|指南)|(?:采购|库存)清单')
# Strip a version only when it is the final, syntactically complete tag.
# Extra file extensions or a controlled subject in parentheses are not tags.
EDITION = (r'(?:(?:[0-9]{4}年)?(?:新|旧|最新|正式|修订|修正|更新|增补|试用|'
           r'发布|内部|再|初|试行|通用|培训|完整|精简|简明|简化|标准|详细|第'+NUMBER+r'|[0-9]{4}年?)版|'
           r'(?:V|Rev\.?|版本)[0-9]+(?:\.[0-9]+){0,3}版?)')
# Strip stacked annotations one complete suffix at a time. Unrecognised
# content, in particular a machining payload, remains part of the title.
NOTE = r'(?:修订|增订|更新|重印|(?:含|附|包含)?安全(?:须知|提示|注意事项))'
BRACKETED = r'(?:'+EDITION+'|'+NOTE+r')'
EDITION_SUFFIX = re.compile(r'(?:\('+BRACKETED+r'\)|\['+BRACKETED+r'\]|'+EDITION+r')$',re.I)
SUPPORT_TITLE = re.compile(
    r'(?P<subject>[\w\-]{1,40}?)的?(?P<purpose>'+PURPOSE+r')',re.I)
EQUIPMENT = re.compile(
    r'(?:机床|[车铣钻磨镗刨冲锯]床|中心|设备|装备|系统|装置|工具|仪器|机械|机|车间|工厂|实验室|工作站|产线)$')
CONTROLLED_WORK = re.compile(
    r'程序|指令|代码|轨迹|刀路|刀轨|刀位|参数|用量|工序|工艺卡|工艺图|工艺包|加工包|'
    r'清单|方案|规程|规范|路径|作业指导书|设计|切削表|tool[\s_-]*path|G[\s_-]*code',re.I)


def reference_document(stem):
    if REFERENCE_DOC.fullmatch(stem):
        return True
    title=re.sub(r'[\s_-]+','',stem)
    while (tag:=EDITION_SUFFIX.search(title)):
        title=title[:tag.start()]
    if title.endswith('安全操作规程'):
        machine=title[:-len('安全操作规程')].removesuffix('的')
        return bool(EQUIPMENT.search(machine) and not CONTROLLED_WORK.search(machine))
    match=SUPPORT_TITLE.fullmatch(title)
    if not match:
        return False
    subject=match['subject']
    # "工艺参数使用说明" documents how to read the fields. A parameter
    # table, a machine-specific set of values or an NC file is controlled.
    if subject=='工艺参数':
        return match['purpose'] in ('使用说明','使用指南','使用手册')
    if CONTROLLED_WORK.search(subject):
        return False
    return bool(EQUIPMENT.search(subject) or subject=='机加工' or
                re.fullmatch(r'(?:'+PROCESS_FAMILY+r')(?:工艺)?',subject,re.I))


def artifact(name):
    name=unicodedata.normalize('NFKC',str(name))
    path=Path(name)
    ext=path.suffix.lower()
    if ext in CAM:
        return True
    if ext in {'.md','.txt','.pdf','.docx','.rst'} and reference_document(path.stem):
        return False
    return bool(OUTPUT.search(name) or COMPOUND_FILE.search(name))


def downstream(request, inputs=()):
    if any(p.suffix.lower() in CAM or p.resolve().suffix.lower() in CAM for p in inputs) or manufacturing(request,inputs):
        return True
    # Read-only diagnosis and quotation of existing records do not commission a new package.
    for part in active_clauses(request):
        if re.search(r'(?:^|后|和|及|与|再|并)加工$',part) or manufacturing(part,inputs) or OUTPUT.search(part) or (
                ACTION.search(part) and re.search(PROCESS_FAMILY,part,re.I)):
            return True
    return False


def identity(value, people):
    def normalized(s):
        return unicodedata.normalize('NFKC',s).strip().casefold()
    matches=[k for k,r in people.items() if normalized(value) in
             (normalized(k),normalized(r['name']))]
    require(value!='-' and len(matches)==1,'UNKNOWN_OR_AMBIGUOUS_IDENTITY')
    return matches[0]


def coverage(root,rows,rc):
    """Each BOM position must link to registered files, in both directions."""
    positions=set()
    linked=set()
    used=set()
    for key,row in rows.items():
        path=root/row['path']
        if row['kind']=='bom':
            with path.open(encoding='utf-8-sig',newline='') as src:
                reader=csv.DictReader(src,delimiter='\t',strict=True)
                require((reader.fieldnames or []).count('id')==1,'BOM_FORMAT')
                for line in reader:
                    pos=(key,line['id'])
                    require(line['id'] and pos not in positions,'BOM_POSITION')
                    positions.add(pos)
        if row['kind']=='references':
            for ref in rc.table(path,'id position drawing model assembly bom').values():
                for kind in ('drawing','model','assembly','bom'):
                    require(rows.get(ref[kind],{}).get('kind')==kind,'BAD_REFERENCE')
                    used.add(ref[kind])
                linked.add((ref['bom'],ref['position']))
    require(positions and positions==linked and
            all(k in used for k,r in rows.items() if r['kind'] in
                ('drawing','model','assembly','bom')),'PART_COVERAGE')


def project_root():
    tools=Path(__file__).resolve().parent
    return next((p for p in tools.parents if (p/'coordination/status/product.md').is_file()
                 and (p/'dn200-engineering/wf003').is_dir()),None)


def check_workspace(root,revision,workspace,inputs):
    project=project_root()
    if not project:return
    is_release=re.fullmatch(r'R\d\d[A-Z]-\d{8}',revision)
    if not is_release and not any(p.resolve().is_relative_to(project) for p in (root,workspace,*inputs)):
        return
    require(is_release and root==project/'coordination/reviews'/revision/'图审'
            and workspace==project/'outputs'/('rd-'+revision.lower()),'WRONG_RELEASE_WORKSPACE')
    require((project/'coordination/handoffs/WF-001'/revision/'README.md').is_file(),'MISSING_HANDOFF')
    return project


def issue_tables(root,workspace,project,revision):
    tables={root/'records/issues.tsv':root}
    bases=[workspace,root]
    if project:
        bases.extend([project/'coordination/handoffs/WF-001'/revision,
                      project/'inputs'/('rd-'+revision.lower()),root.parent])
        for base in (project,project/'coordination'):
            path=base/'records/issues.tsv'
            if path.exists() or path.is_symlink():tables[path]=base
    for base in bases:
        require(base.resolve()==base,'RECORDS_REDIRECT')
        for path in base.rglob('records/issues.tsv'):
            tables[path]=path.parent.parent
        require(not (base/'records').is_symlink(),'RECORDS_REDIRECT')
    return tables


def inspect(root, revision, inputs=(), workspace=None):
    import execution_evidence as ee
    root=Path(root).absolute()
    require(root.resolve()==root and root.is_dir() and re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9._-]*',revision),'NO_FROZEN_PACKAGE')
    workspace=Path(workspace or Path.cwd()).absolute()
    require(workspace.resolve()==workspace and workspace.is_dir(),'BAD_WORKSPACE')
    project=check_workspace(root,revision,workspace,inputs)
    manifest=root/'drawing-inputs.tsv'
    require(manifest.is_file() and not manifest.is_symlink(),'NO_INPUTS')
    fingerprint=ee.rc.digest(manifest)
    rows=ee.rc.table(manifest,FILES)
    require({r['kind'] for r in rows.values()} >= {'drawing','model','assembly','bom','references'},'INCOMPLETE_SCOPE')
    files={}
    live={}
    authors=set()
    for r in rows.values():
        p=ee.rc.local_source(root,r['path'])
        require(p not in files and p==root/r['path'] and p.is_file() and p.stat().st_size>0
                and ee.rc.digest(p)==r['sha256'] and r['revision']==revision
                and r['author']!='-', 'STALE_OR_MISSING_FILE')
        source=ee.rc.local_source(workspace,r['live'])
        require(source==workspace/r['live'] and root not in source.parents
                and source not in live and source.is_file() and not source.samefile(p)
                and ee.rc.digest(source)==r['sha256'],'LIVE_INPUT_CHANGED')
        live[source]=r['sha256']
        files[p]=r['sha256']
        authors.add(r['author'])
    for path in inputs:
        if path.suffix.lower() in CAD|CAM or path.resolve().suffix.lower() in CAD|CAM:
            require(path.absolute()==path.resolve() and path.resolve() in live,'UNREVIEWED_CAD')
    coverage(root,rows,ee.rc)
    # Freeze first review as the basis of the independent TASK. Its final product
    # and latest PASS event must be verified by the existing WF-001 trust chain.
    first=root/'review-1.tsv'
    require(first.is_file() and not first.is_symlink(),'ROUND_1_MISSING')
    one=ee.one(first,ROUND)
    require(one['id']=='R1' and one['revision']==revision and one['manifest']==fingerprint
            and one['unresolved']=='0' and one['reviewer']!='-' and one['report']!='-','ROUND_1_OPEN')
    records=root/'records'
    require(records.resolve()==records,'RECORDS_REDIRECT')
    bundle=ee.active(records,root,'TASK','DRAW-REVIEW-2')
    folder,plan,people,sources=bundle
    require(plan['revision']==revision and plan['input_sha']==fingerprint
            and plan['basis_sha']==ee.rc.digest(first),'ROUND_2_WRONG_INPUT')
    reviewer=plan['reviewer']
    excluded={identity(value,people) for value in authors|{one['reviewer'],plan['executor']}}
    require(identity(reviewer,people)==reviewer and reviewer not in excluded and
            all(unicodedata.normalize('NFKC',people[k]['name']).strip().casefold()!=
                unicodedata.normalize('NFKC',people[reviewer]['name']).strip().casefold()
                and (not people[k].get('public_key') or
                     people[k]['public_key']!=people[reviewer].get('public_key'))
                for k in excluded),'NOT_INDEPENDENT')
    product=folder/'product'
    require(product.resolve()==product and product.is_file(),'ROUND_2_MISSING')
    product_sha=ee.rc.digest(product)
    decision=ee.verified_decision(records,root,bundle,'review')
    tables=issue_tables(root,workspace,project,revision)
    for path,base in tables.items():
        require(path.resolve()==path and path.is_file(),'RECORDS_REDIRECT')
        files[path]=ee.rc.digest(path)
        for key in ee.rc.table(path,ee.rc.ISSUES,empty=True):
            require(not ee.origin_problem(path.parent,base,'ER',key,close=True),'OPEN_LINKED_ISSUE')
    two=ee.one(product,ROUND)
    require(two['id']=='R2' and two['reviewer']==reviewer and two['revision']==revision
            and two['manifest']==fingerprint and two['unresolved']=='0' and two['report']!='-',
            'ROUND_2_OPEN')
    require(ee.rc.digest(manifest)==fingerprint and ee.rc.digest(first)==plan['basis_sha']
            and product.resolve()==product and ee.rc.digest(product)==product_sha
            and issue_tables(root,workspace,project,revision)==tables
            and all(p.resolve()==p and ee.rc.digest(p)==h
                    for group in (files,live) for p,h in group.items()),'INPUT_DRIFT')
    return hashlib.sha256((str(workspace)+'\n'+fingerprint+decision+product_sha+ee.rc.digest(Path(__file__))).encode()).hexdigest()


def needs_review(folder):
    if any((folder/name).exists() for name in (PIN,'process.sha256','selection.sha256','selection.tsv')):
        return True
    route=folder/'route.tsv'
    request=folder/'request.md'
    return ((route.is_file() and '制造方案前置审查' in route.read_text()) or
            (request.is_file() and downstream(request.read_text())))


def intake(text,inputs,previous,root,revision):
    if not (downstream(text,inputs) or root or revision or (previous and needs_review(previous))):
        return ''
    require(root and revision,'TWO_ROUNDS_BEFORE_PROCESS_OR_CAM')
    root=root.absolute()
    workspace=Path.cwd()
    require(not any(c in str(root)+str(workspace) for c in '\t\r\n'),'BAD_ROOT')
    proof=inspect(root,revision,inputs,workspace)
    project=check_workspace(root,revision,workspace,inputs)
    if project:
        heading=('\n'+(project/'coordination/status/product.md').read_text()).rsplit('\n## ',1)[-1].splitlines()[0]
        require(re.search(r'\b'+re.escape(revision.split('-')[0])+r'\b',heading),'STALE_RELEASE')
        hand=project/'coordination/handoffs/WF-001'
        current=sorted(d.name for d in hand.glob(revision.split('-')[0]+'-*') if
                       re.fullmatch(r'R\d\d[A-Z]-\d{8}',d.name) and (d/'README.md').is_file())
        require(current and current[-1]==revision,'STALE_RELEASE')
    return f'{root}\t{revision}\t{workspace}\t{proof}\n'


def recheck(folder):
    pin=folder/PIN
    if pin.is_file():
        fields=pin.read_text().rstrip('\n').split('\t')
        require(len(fields)==4 and not pin.is_symlink(),'LEGACY_PIN')
        root,revision,workspace,expected=fields
        require(inspect(Path(root),revision,workspace=workspace)==expected,'REVIEW_CHANGED')
    elif needs_review(folder):
        raise ValueError('DRAWING_REVIEW_REQUIRED LEGACY_REQUEST')
