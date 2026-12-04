"""Offline teaching notebooks. All assets are local; never install at lesson runtime."""
import csv,io,json,pathlib,textwrap,uuid

LESSONS=[]
def lesson(key,title,group,backend,goals,sections,exercise,solution,source='',minutes=35):
    LESSONS.append(dict(key=key,title=title,group=group,backend=backend,npu='NPU' in backend,
        goals=goals,sections=sections,exercise=exercise,solution=solution,source=source or ('https://docs.python.org/3.9/tutorial/' if key.startswith('py-') else ''),minutes=minutes))
def section(title,explanation,code):return title,explanation,textwrap.dedent(code).strip()+'\n'

lesson('py-types','Python 基础语法与数据类型','基础实训','CPU',
 ['使用变量、数值和字符串','理解类型转换与格式化输出','用断言检查计算结果'],[
 section('变量与表达式','先运行示例，再修改采样数量和间隔。注意 `/` 与 `//` 的区别。','''
 samples, interval = 12, 0.25
 duration = samples * interval
 print('采样数量:', samples, '总时长:', duration, '秒')
 print('整除与余数:', 17 // 5, 17 % 5)
 assert duration == 3.0
 '''),
 section('字符串、布尔值与转换','读取配置时通常得到字符串，需要显式转换后再计算。','''
 config = {'count': '16', 'threshold': '0.75', 'enabled': 'true'}
 count = int(config['count'])
 threshold = float(config['threshold'])
 enabled = config['enabled'].lower() == 'true'
 summary = f'共 {count} 次，阈值 {threshold:.2f}，启用={enabled}'
 print(summary)
 assert isinstance(count, int) and isinstance(threshold, float)
 assert enabled and count * threshold == 12
 '''),
 section('数值比较','浮点数比较使用容差；输入数据不合法时不应静默转换。','''
 import math
 print('0.1 + 0.2 =', 0.1 + 0.2)
 assert math.isclose(0.1 + 0.2, 0.3)
 raw = '  42  '
 assert int(raw.strip()) == 42
 print('类型:', type(raw).__name__, type(int(raw)).__name__)
 ''')],
 '将摄氏温度转换为华氏温度，返回带 1 位小数的字符串。检查 0°C、100°C、-40°C 三个边界输入。',
 '''def to_fahrenheit(celsius):
     return f'{celsius * 9 / 5 + 32:.1f} °F'
 assert to_fahrenheit(0) == '32.0 °F'
 assert to_fahrenheit(100) == '212.0 °F'
 assert to_fahrenheit(-40) == '-40.0 °F'
 print([to_fahrenheit(t) for t in [0, 25, 100, -40]])''')

lesson('py-control','Python 条件判断与循环','基础实训','CPU',
 ['编写分支与循环','使用 enumerate、range 和列表推导式','处理空集合和边界值'],[
 section('条件判断','使用模拟测量值分类，分类顺序决定边界值归属。','''
 def level(value):
     if value >= 90:
         return '高'
     elif value >= 60:
         return '中'
     return '低'
 readings = [59, 60, 75, 89, 90]
 for index, value in enumerate(readings, start=1):
     print(index, value, level(value))
 assert [level(v) for v in [59, 60, 90]] == ['低', '中', '高']
 '''),
 section('循环、累加与筛选','比较普通循环与列表推导式，结果应一致。','''
 values = list(range(1, 11))
 selected = []
 for value in values:
     if value % 2:
         continue
     selected.append(value * value)
 compact = [value ** 2 for value in values if value % 2 == 0]
 assert selected == compact == [4, 16, 36, 64, 100]
 print('偶数的平方:', selected, '总和:', sum(selected))
 '''),
 section('while 与提前退出','模拟有限次重试，不发送真实网络请求。','''
 results = iter([False, False, True])
 attempts = 0
 while attempts < 5:
     attempts += 1
     if next(results, False):
         break
 assert attempts == 3
 print('在第', attempts, '次成功')
 ''')],
 '统计有效分数中的及格人数；忽略 None，拒绝超出 0–100 的分数。增加空列表与全不及格的检查。',
 '''def count_passed(scores):
     total = 0
     for score in scores:
         if score is None:
             continue
         if not 0 <= score <= 100:
             raise ValueError('分数越界')
         if score >= 60:
             total += 1
     return total
 assert count_passed([59, 60, 100, None]) == 2
 assert count_passed([]) == 0
 assert count_passed([0, 59]) == 0
 print('及格人数:', count_passed([88, 55, None, 76]))''')

lesson('py-collections','Python 列表、字典与集合','基础实训','CPU',
 ['掌握常用容器与切片','统计频数和分组数据','理解浅拷贝与嵌套对象'],[
 section('列表与元组','切片不修改原始列表；元组适合表示固定结构。','''
 points = [(1, 2), (3, 4), (5, 6)]
 reversed_points = points[::-1]
 xs = [point[0] for point in points]
 assert xs == [1, 3, 5] and reversed_points[0] == (5, 6)
 print('坐标:', points, 'X 轴:', xs)
 '''),
 section('字典与频数','分别使用手工累计和标准库 Counter，检查结果。','''
 from collections import Counter, defaultdict
 labels = ['cat', 'dog', 'cat', 'bird', 'dog', 'cat']
 counts = {}
 for label in labels:
     counts[label] = counts.get(label, 0) + 1
 assert counts == dict(Counter(labels))
 groups = defaultdict(list)
 for index, label in enumerate(labels):
     groups[label].append(index)
 print('频数:', counts, '位置分组:', dict(groups))
 '''),
 section('集合与深拷贝','浅拷贝仍共享内部列表，修改前要确认是否需要深拷贝。','''
 import copy
 expected, observed = {'cat', 'dog', 'bird'}, {'cat', 'dog'}
 assert expected - observed == {'bird'}
 original = {'scores': [60, 80]}
 independent = copy.deepcopy(original)
 independent['scores'].append(90)
 assert original['scores'] == [60, 80]
 print('缺少类别:', expected - observed)
 ''')],
 '对姓名列表去重并保留首次出现的顺序，不要使用会打乱顺序的集合转换。',
 '''def unique_in_order(names):
     seen, result = set(), []
     for name in names:
         if name not in seen:
             seen.add(name)
             result.append(name)
     return result
 assert unique_in_order(['甲', '乙', '甲', '丙']) == ['甲', '乙', '丙']
 assert unique_in_order([]) == []
 print(unique_in_order(['A', 'B', 'A', 'C', 'B']))''')

lesson('py-functions','Python 函数、参数与作用域','基础实训','CPU',
 ['设计可复用函数','理解默认参数和关键字参数','避免可变默认参数与隐式全局状态'],[
 section('输入与返回值','函数不依赖外部变量，空输入有明确的处理方式。','''
 def mean(values):
     if not values:
         raise ValueError('数据不能为空')
     return sum(values) / len(values)
 assert mean([1, 2, 3]) == 2
 print('平均值:', mean([75, 88, 92]))
 '''),
 section('参数形式','使用只允许关键字传入的参数表达可选配置。','''
 def scale(values, factor=1.0, *, offset=0.0):
     return [value * factor + offset for value in values]
 assert scale([1, 2], 2, offset=1) == [3, 5]
 assert scale([1, 2]) == [1, 2]
 print(scale([0, 10, 20], factor=0.1, offset=-1))
 '''),
 section('默认参数与作用域','每次调用都创建独立结果，避免列表跨调用共享。','''
 def append_label(label, labels=None):
     if labels is None:
         labels = []
     return labels + [label]
 first, second = append_label('A'), append_label('B')
 assert first == ['A'] and second == ['B']
 def make_offset(offset):
     return lambda value: value + offset
 assert make_offset(3)(5) == 8
 print('两次独立调用:', first, second)
 ''')],
 '实现区间归一化函数：将最小值映射到 0，最大值映射到 1；所有数相等时返回全 0。',
 '''def normalize(values):
     if not values:
         return []
     lo, hi = min(values), max(values)
     return [0.0] * len(values) if hi == lo else [(v-lo)/(hi-lo) for v in values]
 assert normalize([2, 4, 6]) == [0, 0.5, 1]
 assert normalize([7, 7]) == [0, 0]
 assert normalize([]) == []
 print(normalize([10, 15, 20]))''')

lesson('py-text','Python 字符串与正则解析','基础实训','CPU',
 ['清理与格式化文本','使用正则提取结构化字段','区分无效记录与有效记录'],[
 section('字符串清理','处理空白、大小写和固定分隔符，不依赖外部服务。','''
 raw = '  Device-A, temperature, 26.5  '
 device, metric, value = [part.strip() for part in raw.split(',')]
 reading = {'device': device.lower(), 'metric': metric, 'value': float(value)}
 assert reading['value'] == 26.5
 print(reading)
 '''),
 section('正则表达式','fullmatch 要求整行符合格式；命名分组使后续代码可读。','''
 import re
 pattern = re.compile(r'(?P<level>INFO|WARN|ERROR) device=(?P<device>[A-Z]\\d+) value=(?P<value>-?\\d+(?:\\.\\d+)?)')
 lines = ['INFO device=A1 value=26.5', 'WARN device=B2 value=-3', 'broken record']
 parsed, rejected = [], []
 for line in lines:
     match = pattern.fullmatch(line)
     if match:
         row = match.groupdict()
         row['value'] = float(row['value'])
         parsed.append(row)
     else:
         rejected.append(line)
 assert len(parsed) == 2 and len(rejected) == 1
 print('解析结果:', parsed, '无效行:', rejected)
 '''),
 section('统计与展示','将文本处理结果转为可检索的字典。','''
 from collections import Counter
 level_counts = Counter(row['level'] for row in parsed)
 formatted = [f"{row['device']}: {row['value']:.1f}" for row in parsed]
 assert level_counts['WARN'] == 1
 print('级别统计:', dict(level_counts))
 print('\\n'.join(formatted))
 ''')],
 '解析形如 sensor-01:12.5 的记录；无效行返回 None，设备编号保留为字符串。',
 '''def parse_sensor(text):
     match = re.fullmatch(r'sensor-(\\d+):(-?\\d+(?:\\.\\d+)?)', text.strip())
     return None if match is None else (match[1], float(match[2]))
 assert parse_sensor(' sensor-01:12.5 ') == ('01', 12.5)
 assert parse_sensor('bad') is None
 assert parse_sensor('sensor-02:-3') == ('02', -3.0)
 print(parse_sensor('sensor-03:28.4'))''')

lesson('py-files','Python 文件、JSON 与 CSV','基础实训','CPU',
 ['使用 pathlib 管理相对路径','读写 UTF-8、JSON 和 CSV','将结果保存在自己的实验目录'],[
 section('目录与文本文件','所有输出均位于当前个人实例的 outputs 目录。','''
 from pathlib import Path
 output = Path('outputs'); output.mkdir(exist_ok=True)
 text_file = output / 'note.txt'
 text_file.write_text('这是我的 Python 文件实验。\\n', encoding='utf-8')
 assert 'Python' in text_file.read_text(encoding='utf-8')
 print(text_file.resolve())
 '''),
 section('JSON 序列化','字典与列表适合保存结构化配置，ensure_ascii=False 保留中文。','''
 import json
 config = {'实验': '文件读写', 'batch_size': 4, 'labels': ['正常', '异常']}
 config_file = output / 'config.json'
 config_file.write_text(json.dumps(config, ensure_ascii=False, indent=2), encoding='utf-8')
 restored = json.loads(config_file.read_text(encoding='utf-8'))
 assert restored == config
 print(restored)
 '''),
 section('CSV 表格','优先使用 DictReader/DictWriter，避免自行拼接带逗号的字段。','''
 import csv
 rows = [{'name': '实验甲', 'score': 82}, {'name': '实验乙', 'score': 95}]
 path = output / 'scores.csv'
 with path.open('w', encoding='utf-8', newline='') as handle:
     writer = csv.DictWriter(handle, fieldnames=['name', 'score'])
     writer.writeheader(); writer.writerows(rows)
 with path.open(encoding='utf-8', newline='') as handle:
     recovered = list(csv.DictReader(handle))
 assert [int(row['score']) for row in recovered] == [82, 95]
 print(recovered)
 ''')],
 '读取刚生成的 CSV，筛选分数不低于 90 的记录，写入 JSON 后再读回检查。',
 '''selected = [dict(name=row['name'], score=int(row['score'])) for row in recovered if int(row['score']) >= 90]
 result_file = output / 'selected.json'
 result_file.write_text(json.dumps(selected, ensure_ascii=False, indent=2), encoding='utf-8')
 assert json.loads(result_file.read_text(encoding='utf-8')) == [{'name': '实验乙', 'score': 95}]
 print('已生成:', result_file)''')

lesson('py-errors','Python 异常处理与日志','基础实训','CPU',
 ['精确捕获预期异常','验证参数并报告错误原因','使用日志记录有效与无效输入'],[
 section('明确的异常类型','将无效输入转为可理解的错误，而不是吞掉所有异常。','''
 def parse_count(raw):
     count = int(raw)
     if count <= 0:
         raise ValueError('数量必须大于 0')
     return count
 for raw in ['4', '0', 'bad']:
     try:
         print('有效:', parse_count(raw))
     except ValueError as error:
         print('无效:', raw, str(error))
 assert parse_count('8') == 8
 '''),
 section('记录到自己的文件','日志便于复现实验；不向公共系统日志写入密码等内容。','''
 import logging
 from pathlib import Path
 output = Path('outputs'); output.mkdir(exist_ok=True)
 logger = logging.getLogger('lesson.errors'); logger.setLevel(logging.INFO)
 handler = logging.FileHandler(output / 'validation.log', encoding='utf-8', mode='w')
 handler.setFormatter(logging.Formatter('%(levelname)s %(message)s'))
 logger.addHandler(handler)
 try:
     for raw in ['3', '-1', 'invalid']:
         try:
             logger.info('count=%d', parse_count(raw))
         except ValueError as error:
             logger.warning('rejected=%s reason=%s', raw, error)
 finally:
     logger.removeHandler(handler); handler.close()
 text = (output / 'validation.log').read_text(encoding='utf-8')
 assert text.count('WARNING') == 2
 print(text)
 ''')],
 '将列表中的合法数字转换为浮点数，分别返回成功值和失败项，检查 0 与负数仍是合法数值。',
 '''def convert_values(raw_values):
     good, bad = [], []
     for value in raw_values:
         try:
             good.append(float(value))
         except (ValueError, TypeError):
             bad.append(value)
     return good, bad
 good, bad = convert_values(['2.5', 0, '-3', 'bad', None])
 assert good == [2.5, 0.0, -3.0] and bad == ['bad', None]
 print('合法:', good, '失败:', bad)''')

lesson('py-oop','Python 类、对象与数据类','基础实训','CPU',
 ['用数据类表达实验记录','通过方法维护对象状态','验证继承与输入约束'],[
 section('数据类','给同一种记录定义清晰结构，不把无关字段散落在多个列表里。','''
 from dataclasses import dataclass, asdict
 @dataclass
 class Reading:
     device: str
     value: float
     unit: str = 'C'
     def formatted(self):
         return f'{self.device}: {self.value:.1f} {self.unit}'
 reading = Reading('sensor-A', 25.5)
 assert reading.formatted() == 'sensor-A: 25.5 C'
 print(asdict(reading), reading.formatted())
 '''),
 section('对象状态与方法','每个对象维护自己的测量值，避免共享可变类变量。','''
 class Recorder:
     def __init__(self, name):
         self.name, self.values = name, []
     def add(self, value):
         self.values.append(float(value))
     def mean(self):
         if not self.values:
             raise ValueError('还没有测量值')
         return sum(self.values) / len(self.values)
 a, b = Recorder('A'), Recorder('B')
 a.add(10); a.add(20); b.add(5)
 assert a.mean() == 15 and b.mean() == 5
 print(a.name, a.values, a.mean())
 '''),
 section('继承与约束','子类可以收紧输入条件，同时复用父类统计方法。','''
 class NonnegativeRecorder(Recorder):
     def add(self, value):
         if float(value) < 0:
             raise ValueError('只接受非负数')
         super().add(value)
 checked = NonnegativeRecorder('checked')
 checked.add(4); checked.add(8)
 assert checked.mean() == 6
 print(checked.mean())
 ''')],
 '扩展 Recorder，增加返回最小值、最大值、样本数的 summary 方法，并验证两个对象不会串数据。',
 '''class SummaryRecorder(Recorder):
     def summary(self):
         if not self.values:
             return {'count': 0, 'min': None, 'max': None}
         return {'count': len(self.values), 'min': min(self.values), 'max': max(self.values)}
 x, y = SummaryRecorder('X'), SummaryRecorder('Y')
 x.add(3); x.add(9)
 assert x.summary() == {'count': 2, 'min': 3.0, 'max': 9.0}
 assert y.summary()['count'] == 0
 print(x.summary())''')

lesson('py-modules','Python 模块组织与单元测试','基础实训','CPU',
 ['将函数组织为本地模块','编写正常和边界条件测试','读取测试结果定位错误'],[
 section('创建自己的小模块','只在本实验目录创建 lesson_tools，不修改系统环境。','''
 from pathlib import Path
 import importlib
 module_file = Path('lesson_tools.py')
 module_file.write_text("def mean(values):\\n    if not values:\\n        raise ValueError('empty input')\\n    return sum(values) / len(values)\\n", encoding='utf-8')
 importlib.invalidate_caches()
 import lesson_tools
 importlib.reload(lesson_tools)
 assert lesson_tools.mean([2, 4, 6]) == 4
 print('模块来源:', lesson_tools.__file__)
 '''),
 section('用 unittest 验证行为','测试正常值、空输入和单元素输入。修改模块后可重新运行。','''
 import unittest, sys
 class MeanTests(unittest.TestCase):
     def test_normal(self):
         self.assertEqual(lesson_tools.mean([1, 2, 3]), 2)
     def test_single(self):
         self.assertEqual(lesson_tools.mean([7]), 7)
     def test_empty(self):
         with self.assertRaises(ValueError):
             lesson_tools.mean([])
 suite = unittest.defaultTestLoader.loadTestsFromTestCase(MeanTests)
 result = unittest.TextTestRunner(stream=sys.stdout, verbosity=2).run(suite)
 assert result.wasSuccessful()
 ''')],
 '增加一个含负数的小数输入测试。再观察把预期结果故意写错时的失败信息，最后改回正确结果。',
 '''class DecimalTests(unittest.TestCase):
     def test_mixed(self):
         self.assertAlmostEqual(lesson_tools.mean([-1.5, 2.5]), 0.5)
 result = unittest.TextTestRunner(stream=sys.stdout).run(unittest.defaultTestLoader.loadTestsFromTestCase(DecimalTests))
 assert result.wasSuccessful()
 print('模块与测试实验完成')''')

lesson('py-numpy','NumPy 数组、索引与向量化','基础实训','CPU',
 ['理解 shape、dtype 与广播','使用布尔索引处理数据','比较向量化结果与逐行计算'],[
 section('数组结构','本例使用小型模拟传感器数据，行表示时间点，列表示通道。','''
 import numpy as np
 data = np.array([[10, 20, 30], [12, 24, 36], [14, 28, 42], [16, 32, 48]], dtype=np.float32)
 print('shape:', data.shape, 'dtype:', data.dtype)
 print('第二通道:', data[:, 1])
 assert data.shape == (4, 3) and data[:, 1].tolist() == [20, 24, 28, 32]
 '''),
 section('广播与统计','先按列求均值，再利用广播进行中心化。','''
 means = data.mean(axis=0, keepdims=True)
 centered = data - means
 assert np.allclose(centered.mean(axis=0), 0)
 print('各通道均值:', means)
 print('中心化结果:', centered)
 print('大于 30 的数据:', data[data > 30])
 '''),
 section('矩阵运算','检查向量化计算与逐行点积是否一致。','''
 weights = np.array([0.2, 0.3, 0.5], dtype=np.float32)
 scores = data @ weights
 reference = np.array([sum(float(v)*float(w) for v,w in zip(row,weights)) for row in data])
 assert np.allclose(scores, reference)
 print('加权结果:', scores)
 ''')],
 '实现按列 min-max 归一化。某列最大值等于最小值时，该列输出 0，避免除零。',
 '''def normalize_columns(array):
     lo, hi = array.min(axis=0), array.max(axis=0)
     span = hi - lo
     return np.divide(array-lo, span, out=np.zeros_like(array, dtype=np.float32), where=span!=0)
 normalized = normalize_columns(data)
 assert np.allclose(normalized[0], 0) and np.allclose(normalized[-1], 1)
 assert np.allclose(normalize_columns(np.ones((3, 2), dtype=np.float32)), 0)
 print(normalized)''')

lesson('py-pandas','Pandas 数据清洗与分组统计','基础实训','CPU',
 ['读取本地 CSV 样例','处理重复和无效分数','分组汇总并导出结果'],[
 section('读取与检查','data/scores.csv 为随课程提供的虚构教学数据，包含重复和无效项。','''
 import pandas as pd
 raw = pd.read_csv('data/scores.csv')
 print(raw.to_string(index=False))
 print('数据类型:', raw.dtypes.to_dict())
 assert len(raw) == 10
 '''),
 section('清洗规则','先去重，再转换分数并筛除缺失、越界项。记录清洗前后的数量。','''
 clean = raw.drop_duplicates(subset=['name', 'course']).copy()
 clean['score'] = pd.to_numeric(clean['score'], errors='coerce')
 clean = clean[clean['score'].between(0, 100)].copy()
 clean['passed'] = clean['score'] >= 60
 assert len(clean) == 6
 print('保留记录数:', len(clean), '移除记录数:', len(raw)-len(clean))
 print(clean.to_string(index=False))
 '''),
 section('分组汇总','平均分与及格率是不同指标，应分别计算。','''
 from pathlib import Path
 summary = clean.groupby('class').agg(count=('score', 'size'), mean_score=('score', 'mean'), pass_rate=('passed', 'mean'))
 Path('outputs').mkdir(exist_ok=True)
 summary.to_csv('outputs/class_summary.csv', encoding='utf-8')
 assert summary['count'].sum() == 6
 print(summary.to_string())
 ''')],
 '将及格阈值改为 80，生成各班达标率。检查新达标率不会高于原及格率。',
 '''advanced_rate = clean.assign(advanced=clean['score'] >= 80).groupby('class')['advanced'].mean()
 assert (advanced_rate <= summary['pass_rate']).all()
 advanced_rate.to_csv('outputs/advanced_rate.csv')
 print('80 分达标率:', advanced_rate.to_dict())''')

lesson('py-project','Python 数据分析与可视化综合项目','基础实训','CPU',
 ['串联读入、清洗、统计和绘图','生成 CSV、JSON 和 PNG 成果','用检查点验证整个流程'],[
 section('准备可复用清洗函数','沿用课程中的虚构成绩数据，把清洗规则封装为函数。','''
 import json
 from pathlib import Path
 import pandas as pd
 import matplotlib.pyplot as plt
 def load_scores(path):
     data = pd.read_csv(path).drop_duplicates(['name', 'course']).copy()
     data['score'] = pd.to_numeric(data['score'], errors='coerce')
     return data[data['score'].between(0, 100)].copy()
 data = load_scores('data/scores.csv')
 assert len(data) == 6
 output = Path('outputs'); output.mkdir(exist_ok=True)
 '''),
 section('统计与绘图','图片轴标签使用英文，避免开发板缺少中文字体时出现方框。','''
 summary = data.groupby('class')['score'].agg(['count', 'mean', 'min', 'max'])
 fig, ax = plt.subplots(figsize=(6, 4))
 ax.bar(summary.index, summary['mean'], color=['#2467eb', '#22a699'])
 ax.set(xlabel='Class', ylabel='Mean score', ylim=(0, 100), title='Class score comparison')
 fig.tight_layout(); fig.savefig(output / 'class_scores.png', dpi=140)
 plt.show(); plt.close(fig)
 summary.to_csv(output / 'summary.csv')
 assert (output / 'class_scores.png').stat().st_size > 1000
 print(summary.to_string())
 '''),
 section('生成成果清单','结果清单记录输入数量、有效数量和输出文件，便于下次继续实验。','''
 manifest = {'input_rows': 10, 'valid_rows': len(data), 'classes': summary.index.tolist(), 'files': ['summary.csv', 'class_scores.png']}
 (output / 'manifest.json').write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding='utf-8')
 assert json.loads((output / 'manifest.json').read_text())['valid_rows'] == 6
 print('成果文件:', [p.name for p in output.iterdir()])
 ''')],
 '增加“各班最高分”图，保存为 max_scores.png。完成后点击平台“保存实验”，结束并重新进入检查成果仍在。',
 '''fig, ax = plt.subplots(figsize=(6, 4))
 ax.bar(summary.index, summary['max'], color='#7b61a8')
 ax.set(xlabel='Class', ylabel='Maximum score', ylim=(0, 100), title='Maximum score by class')
 fig.tight_layout(); fig.savefig(output / 'max_scores.png', dpi=140); plt.show(); plt.close(fig)
 assert (output / 'max_scores.png').stat().st_size > 1000
 print('综合项目成果检查通过')''',minutes=50)

MS_DOC='https://www.mindspore.cn/tutorials/zh-CN/r2.4.10/index.html'
ACL_DOC='https://www.hiascend.com/developer/techArticles/20231020-1'
TORCH_DOC='https://github.com/Ascend/pytorch'
ACL_MEMORY_WORKER='''"""One process owns one complete AscendCL lifecycle."""
import json,sys
import acl
import numpy as np

def check(ret,operation):
    if ret!=0:raise RuntimeError(f'{operation} 返回 {ret}')

def copy_session(values):
    source=np.ascontiguousarray(values,dtype=np.float32)
    if source.ndim!=1 or not 0<len(source)<=65536 or not np.isfinite(source).all():
        raise ValueError('请输入 1–65536 个有限 float32 数值')
    restored=np.empty_like(source)
    pointer=None;initialized=False;device_set=False
    try:
        check(acl.init(),'acl.init');initialized=True
        check(acl.rt.set_device(0),'set_device');device_set=True
        pointer,ret=acl.rt.malloc(source.nbytes,0);check(ret,'malloc')
        check(acl.rt.memcpy(pointer,source.nbytes,acl.util.numpy_to_ptr(source),source.nbytes,1),'copy_to_device')
        check(acl.rt.memcpy(acl.util.numpy_to_ptr(restored),restored.nbytes,pointer,source.nbytes,2),'copy_from_device')
        assert np.array_equal(source,restored),'往返数据不一致'
    finally:
        cleanup=[]
        if pointer is not None:cleanup.append(('free',acl.rt.free(pointer)))
        if device_set:cleanup.append(('reset_device',acl.rt.reset_device(0)))
        if initialized:cleanup.append(('finalize',acl.finalize()))
        failed=[(operation,ret) for operation,ret in cleanup if ret!=0]
        if failed:raise RuntimeError('资源释放失败：'+repr(failed))
    return dict(device=0,dtype=str(restored.dtype),values=restored.tolist(),
                bytes=source.nbytes,resources_released=True)

if __name__=='__main__':
    request=json.load(sys.stdin)
    result=copy_session(request['values'])
    print('ACL_MEMORY_RESULT '+json.dumps(result),flush=True)
'''
MS_SETUP='''import os
os.environ['MAX_COMPILE_CORE_NUMBER']='1'
import mindspore as ms
from mindspore import nn, ops, Tensor
import numpy as np
ms.set_context(device_target='Ascend', mode=ms.PYNATIVE_MODE, max_device_memory='2GB')
print('MindSpore:', ms.__version__, '计算后端:', ms.get_context('device_target'))
assert ms.get_context('device_target') == 'Ascend'
'''
MS_NET='''class LinearClassifier(nn.Cell):
    def __init__(self):
        super().__init__()
        self.weight = ms.Parameter(Tensor(np.array([[-1,-0.5,0,0],[1,0.5,0,0]], dtype=np.float16)), name='weight')
        self.bias = ms.Parameter(Tensor(np.zeros(2, dtype=np.float16)), name='bias')
        self.matmul = ops.MatMul(transpose_b=True)
    def construct(self, x):
        return self.matmul(x, self.weight) + self.bias
net = LinearClassifier(); net.set_train(False)
'''
TORCH_SETUP='''import os
os.environ['MAX_COMPILE_CORE_NUMBER']='1'
import torch, torch_npu, numpy as np
torch.set_num_threads(1)
# This board uses ND tensors; keep internal NZ layouts disabled.
torch.npu.config.allow_internal_format=False
torch.npu.set_compile_mode(jit_compile=False)
torch.npu.set_device(0)
print('PyTorch:', torch.__version__, '设备:', torch.npu.current_device())
'''

lesson('acl-memory','AscendCL 内存管理与数据传输','AI 加速实训','AscendCL · NPU',
 ['理解 Host/Device 数据流','分配、复制和释放设备内存','检查返回码并保证资源回收'],[
 section('数据与返回码','板端运行的 Host/Device 共享物理内存背景不改变 API 的资源管理要求。这里验证同步复制，不执行神经网络算子。','''
 import json, subprocess, sys
 from pathlib import Path
 import numpy as np
 worker = Path('acl_memory_worker.py')
 if not worker.is_file() and '__file__' in globals():
     worker = Path(__file__).resolve().with_name('acl_memory_worker.py')
 worker = worker.resolve()
 assert worker.is_file(), '请保留同目录中的 acl_memory_worker.py'
 values = np.arange(16, dtype=np.float32)
 print('输入:', values, '字节数:', values.nbytes)
 '''),
 section('查看设备端 API 与资源释放','运行器源码随实验提供，可以在左侧文件列表打开。注意 malloc、两次 memcpy 以及 finally 中的 free、reset_device、finalize。','''
 from IPython.display import Code, display
 display(Code(worker.read_text(encoding='utf-8'), language='python'))
 '''),
 section('完整的设备内存往返','本机 PyACL 在初始化并释放后，直接在同一进程中再次初始化会返回 100002。本例让一次 SDK 生命周期独立运行，每次分配和复制都在设备上执行；运行器结束后可再次调用，因此同一个 Notebook 可以重复运行。','''
 def roundtrip(values):
     source = np.ascontiguousarray(values, dtype=np.float32)
     process = subprocess.run([sys.executable, str(worker)],
         input=json.dumps({'values': source.tolist()}),
         text=True, capture_output=True, timeout=60)
     if process.returncode != 0:
         raise RuntimeError(process.stderr or process.stdout or '运行器异常退出')
     lines = [line for line in process.stdout.splitlines() if line.startswith('ACL_MEMORY_RESULT ')]
     if not lines:
         raise RuntimeError('设备运行器未返回结果：'+process.stdout)
     result = json.loads(lines[-1].split('ACL_MEMORY_RESULT ', 1)[1])
     restored = np.asarray(result['values'], dtype=np.float32)
     assert result['device'] == 0 and result['resources_released']
     assert result['bytes'] == source.nbytes and np.array_equal(source, restored)
     return restored
 restored = roundtrip(values)
 assert np.array_equal(restored, values)
 print('设备内存往返校验通过:', restored)
 ''')],
 '将数组长度改为 32，并包含负数。检查复制前后数值和 dtype 均一致；不要省略释放流程。',
 '''other = np.linspace(-2, 2, 32, dtype=np.float32)
 copied = roundtrip(other)
 assert copied.dtype == other.dtype and np.array_equal(copied, other)
 print('32 个元素往返通过')''',source=ACL_DOC)

lesson('torch-network','PyTorch 神经网络 NPU 推理','AI 加速实训','PyTorch · Ascend NPU',
 ['构建全连接层与 ReLU 小网络','将模型和输入显式放入 NPU','用 CPU 浮点参考校验 NPU 输出'],[
 section('初始化与固定权重','使用教学用固定参数网络，不下载模型、不进行训练。',TORCH_SETUP),
 section('CPU 参考与 NPU 前向','每层输出通过 hook 检查实际设备。当前板端 Addmm 转置分支缺少预编译核，本课用 nn.Module 和显式 MatMul + Add 实现全连接层，权重按 [输入, 输出] 存储；计算仍在 NPU，参考计算采用 CPU FP32。','''
 class NpuLinear(torch.nn.Module):
     def __init__(self, inputs, outputs):
         super().__init__()
         self.weight = torch.nn.Parameter(torch.zeros(inputs, outputs))
         self.bias = torch.nn.Parameter(torch.zeros(outputs))
     def forward(self, x):
         return torch.matmul(x, self.weight) + self.bias
 model = torch.nn.Sequential(NpuLinear(4, 4), torch.nn.ReLU(), NpuLinear(4, 2)).eval()
 with torch.no_grad():
     model[0].weight.copy_(torch.eye(4)); model[0].bias.zero_()
     model[2].weight.copy_(torch.tensor([[1., 0.], [0., 1.], [1., 0.], [0., 1.]])); model[2].bias.zero_()
 x_cpu = torch.tensor([[1., -2., 3., 4.], [-1., 2., 0., 5.]])
 with torch.no_grad():reference = model(x_cpu).numpy()
 devices = []
 hooks = [m.register_forward_hook(lambda m,i,o:devices.append(str(o.device))) for m in model if isinstance(m,NpuLinear)]
 model = model.half().to('npu:0')
 with torch.no_grad():output = model(x_cpu.half().to('npu:0'))
 torch.npu.synchronize()
 assert str(output.device) == 'npu:0' and devices == ['npu:0', 'npu:0']
 assert np.allclose(output.float().cpu().numpy(), reference, atol=0.01)
 print('参考:', reference, 'NPU:', output.float().cpu().numpy(), '各全连接层设备:', devices)
 for hook in hooks:hook.remove()
 ''')],
 '把第二组输入改为非负值，手算输出后与 NPU 结果比较。推理时保持 no_grad，不改变设备选择。',
 '''exercise_input = torch.tensor([[2., 3., 4., 5.]])
 with torch.no_grad():exercise_output = model(exercise_input.half().to('npu:0'))
 torch.npu.synchronize()
 assert np.allclose(exercise_output.float().cpu().numpy(), [[6., 8.]], atol=0.01)
 print('练习输出:', exercise_output.float().cpu().numpy())''',source=TORCH_DOC)

lesson('ms-tensors','MindSpore 张量与 Ascend 算子','AI 加速实训','MindSpore · Ascend NPU',
 ['理解 Tensor、shape 与 dtype','使用 Ascend 后端执行矩阵运算','将设备结果转回 NumPy 做误差校验'],[
 section('框架与后端','本页实际使用 Ascend；NumPy 负责参考结果和展示。',MS_SETUP),
 section('Tensor 与矩阵乘法','矩阵乘单位阵应保留原值；调用 asnumpy 获取实际运算结果后再校验。','''
 host = np.arange(4096, dtype=np.float32).reshape(64, 64) / 4096
 x = Tensor(host.astype(np.float16))
 identity = Tensor(np.eye(64, dtype=np.float16))
 y = ops.matmul(x, identity)
 result = y.asnumpy()
 assert result.shape == host.shape and np.allclose(result, host, atol=0.002)
 print('shape:', x.shape, 'dtype:', x.dtype, '最大误差:', float(np.abs(result-host).max()))
 '''),
 section('形状变换与归约','观察 keep_dims 对结果形状的影响。','''
 row_means = ops.mean(y, axis=1, keep_dims=True).asnumpy()
 assert row_means.shape == (64, 1)
 assert np.allclose(row_means, host.mean(axis=1, keepdims=True), atol=0.002)
 print('前 4 行均值:', row_means[:4, 0])
 ''')],
 '对矩阵每个元素乘 2 后再减 1，比较 Ascend 结果与 NumPy 参考。',
 '''adjusted = (y * 2 - 1).asnumpy()
 assert np.allclose(adjusted, host * 2 - 1, atol=0.003)
 print('MindSpore Ascend 张量练习通过')''',source=MS_DOC)

lesson('ms-network','MindSpore nn.Cell 网络建模与推理','AI 加速实训','MindSpore · Ascend NPU',
 ['用 nn.Cell 定义网络','设置并检查模型参数','比较分类 logits 与手工参考'],[
 section('初始化 Ascend 环境','本页使用小型固定参数分类器，重点在网络组织和前向推理。',MS_SETUP),
 section('自定义网络','线性层权重形状为 [输出维度, 输入维度]。本课用 MatMul + Add 显式实现线性层及偏置，两步均由 Ascend 执行。',MS_NET),
 section('执行并核验','该分类器用前两个特征的线性组合决定类别；其参数为教学构造，不能当作训练完成的真实模型。','''
 inputs = np.array([[2, 1, 0, 0], [-2, -1, 1, 0], [1, -1, 0, 1]], dtype=np.float16)
 logits = net(Tensor(inputs)).asnumpy()
 weights = np.array([[-1, -0.5, 0, 0], [1, 0.5, 0, 0]], dtype=np.float32)
 reference = inputs.astype(np.float32) @ weights.T
 predictions = logits.argmax(axis=1)
 assert np.allclose(logits, reference, atol=0.01)
 assert predictions.tolist() == [1, 0, 1]
 print('logits:', logits, '预测类别:', predictions)
 print('参数:', [(name, tuple(value.shape)) for name,value in net.parameters_and_names()])
 ''')],
 '构造一条应属于类别 0 的新输入，并解释前两个特征如何决定结果。',
 '''new_input = Tensor(np.array([[-3, 2, 0, 0]], dtype=np.float16))
 prediction = net(new_input).asnumpy().argmax(axis=1)
 assert prediction.tolist() == [0]
 print('新增输入预测:', prediction)''',source=MS_DOC)

lesson('ms-checkpoint','MindSpore 模型参数保存与加载','AI 加速实训','MindSpore · Ascend NPU',
 ['保存本地 checkpoint','恢复网络参数并核对缺失项','理解模型参数与 Notebook 进度的区别'],[
 section('准备网络','Notebook 的保存不等同于模型参数保存；本页将参数写入 outputs。',MS_SETUP+'\n'+MS_NET),
 section('保存并修改参数','先记录原结果，再把参数清零，观察输出变化。','''
 from pathlib import Path
 output = Path('outputs'); output.mkdir(exist_ok=True)
 sample = Tensor(np.array([[2, 1, 0, 0]], dtype=np.float16))
 before = net(sample).asnumpy()
 path = output / 'linear_classifier.ckpt'
 ms.save_checkpoint(net, str(path))
 net.weight.set_data(Tensor(np.zeros((2, 4), dtype=np.float16)))
 changed = net(sample).asnumpy()
 assert not np.allclose(changed, before)
 assert path.stat().st_size > 0
 print('保存前:', before, '参数清零后:', changed, '文件:', path)
 '''),
 section('加载与一致性检查','对缺失参数进行显式检查，避免只看“加载未报错”。','''
 restored = LinearClassifier(); restored.set_train(False)
 parameters = ms.load_checkpoint(str(path))
 missing, unused = ms.load_param_into_net(restored, parameters, strict_load=True)
 assert not missing and not unused
 after = restored(sample).asnumpy()
 assert np.allclose(after, before, atol=0.01)
 print('恢复结果:', after, '缺失参数:', missing, '未使用参数:', unused)
 ''')],
 '对一批新输入比较原参数网络和重新加载的网络。完成后点击平台保存实验，将 checkpoint 一并确认落盘。',
 '''batch = Tensor(np.array([[1, 0, 0, 0], [-1, 0, 0, 0]], dtype=np.float16))
 expected = np.array([[-1, 1], [1, -1]], dtype=np.float16)
 assert np.allclose(restored(batch).asnumpy(), expected, atol=0.01)
 print('批量恢复校验通过，checkpoint 位于:', path)''',source='https://www.mindspore.cn/tutorials/zh-CN/r2.4.10/beginner/save_load.html')

lesson('ms-batches','MindSpore 数据批处理与 NPU 分类推理','AI 加速实训','MindSpore · Ascend NPU',
 ['创建可复现的合成数据集','使用 dataset 批处理数据','累计批量预测并计算准确率'],[
 section('准备分类器','CPU 数据管道负责准备批次，网络前向使用 Ascend。',MS_SETUP+'\n'+MS_NET),
 section('构造数据与标签','这是教学用可分数据，不代表真实数据集泛化能力。','''
 import mindspore.dataset as ds
 features = np.zeros((16, 4), dtype=np.float16)
 features[:, 0] = np.linspace(-4, 4, 16, dtype=np.float16)
 features[:, 1] = np.tile(np.array([-1, 1], dtype=np.float16), 8)
 labels = (features[:, 0] + 0.5 * features[:, 1] > 0).astype(np.int32)
 dataset = ds.NumpySlicesDataset({'features': features, 'label': labels}, shuffle=False, num_parallel_workers=1).batch(4)
 assert dataset.get_dataset_size() == 4
 print('样本数:', len(features), '批次数:', dataset.get_dataset_size())
 '''),
 section('逐批推理与评估','预测顺序和标签顺序要保持一致。不要仅打印一个批次就宣称全数据通过。','''
 predicted, actual = [], []
 for row in dataset.create_dict_iterator(output_numpy=True, num_epochs=1):
     scores = net(Tensor(row['features'])).asnumpy()
     predicted.extend(scores.argmax(axis=1).tolist())
     actual.extend(row['label'].tolist())
 predicted, actual = np.array(predicted), np.array(actual)
 accuracy = float((predicted == actual).mean())
 assert len(predicted) == 16 and accuracy == 1.0
 print('预测:', predicted, '准确率:', accuracy)
 ''')],
 '统计每一类的样本数和预测正确数，检查两类的总数等于 16。',
 '''per_class = {int(label): {'count': int((actual==label).sum()), 'correct': int(((actual==label)&(predicted==actual)).sum())} for label in np.unique(actual)}
 assert sum(row['count'] for row in per_class.values()) == 16
 assert all(row['count'] == row['correct'] for row in per_class.values())
 print('分类统计:', per_class)''',source=MS_DOC,minutes=40)

lesson('ai-preprocess','图像预处理与分类指标','AI 加速实训','CPU',
 ['理解图像维度与通道顺序','完成归一化及 NCHW 转换','计算准确率与混淆矩阵'],[
 section('构造图像并预处理','本页是 CPU 数据准备课程，不占用 NPU。图像为本地生成的教学色块。','''
 import numpy as np, cv2
 from pathlib import Path
 output = Path('outputs'); output.mkdir(exist_ok=True)
 image = np.zeros((96, 128, 3), dtype=np.uint8)
 image[:, :64] = [0, 0, 255]
 image[:, 64:] = [0, 255, 0]
 assert cv2.imwrite(str(output / 'input.png'), image)
 rgb = cv2.cvtColor(cv2.resize(image, (64, 64)), cv2.COLOR_BGR2RGB)
 tensor = np.ascontiguousarray(rgb.transpose(2, 0, 1)[None], dtype=np.float32) / 255
 assert tensor.shape == (1, 3, 64, 64) and tensor.flags.c_contiguous
 print('模型输入:', tensor.shape, tensor.dtype, '范围:', (tensor.min(), tensor.max()))
 '''),
 section('从 logits 得到预测','这里使用固定的示例 logits 解释指标，不把它标为模型推理结果。','''
 from sklearn.metrics import confusion_matrix, accuracy_score
 logits = np.array([[4, 1], [1, 3], [2, 3], [3, 1]], dtype=np.float32)
 truth = np.array([0, 1, 0, 0])
 prediction = logits.argmax(axis=1)
 matrix = confusion_matrix(truth, prediction, labels=[0, 1])
 assert accuracy_score(truth, prediction) == 0.75
 assert matrix.tolist() == [[2, 1], [0, 1]]
 print('混淆矩阵:', matrix, '准确率:', accuracy_score(truth, prediction))
 ''')],
 '分别计算类别 0 和类别 1 的召回率。为什么总准确率相同的模型仍可能有不同的类别表现？',
 '''recall = np.diag(matrix) / matrix.sum(axis=1)
 assert np.allclose(recall, [2/3, 1])
 np.save(output / 'model_input.npy', tensor)
 assert np.load(output / 'model_input.npy').shape == (1, 3, 64, 64)
 print('各类别召回率:', recall)''')

lesson('npu-timing','NPU 推理计时与结果校验','AI 加速实训','PyTorch · Ascend NPU',
 ['区分预热与正式计时','用同步操作测量实际完成时间','将延迟结果与精度校验一起记录'],[
 section('设备与输入','小矩阵延迟包含调用开销，不能据此推导设备 TOPS 或保证比 CPU 快。',TORCH_SETUP),
 section('预热与同步计时','必须同步后再结束计时，避免只测到异步提交时间。','''
 import time, json
 from pathlib import Path
 a_host = np.arange(4096, dtype=np.float32).reshape(64, 64) / 4096
 a = torch.from_numpy(a_host).half().to('npu:0')
 b = torch.eye(64, dtype=torch.float16).to('npu:0')
 for _ in range(3):result = a @ b
 torch.npu.synchronize()
 durations = []
 for _ in range(10):
     torch.npu.synchronize(); start = time.perf_counter()
     result = a @ b
     torch.npu.synchronize(); durations.append((time.perf_counter()-start)*1000)
 assert str(result.device) == 'npu:0'
 assert np.allclose(result.float().cpu().numpy(), a_host, atol=0.002)
 record = {'device': str(result.device), 'iterations': len(durations), 'median_ms': float(np.median(durations)), 'min_ms': min(durations), 'max_ms': max(durations), 'includes_transfer': False}
 Path('outputs').mkdir(exist_ok=True)
 Path('outputs/timing.json').write_text(json.dumps(record, indent=2), encoding='utf-8')
 print(record)
 ''')],
 '再测一次包含 Host→Device 与 Device→Host 复制的端到端延迟，注明计时范围，不能混为同一指标。',
 '''start = time.perf_counter()
 transferred = torch.from_numpy(a_host).half().to('npu:0')
 end_to_end = (transferred @ b).float().cpu().numpy()
 torch.npu.synchronize()
 elapsed_ms = (time.perf_counter()-start)*1000
 assert np.allclose(end_to_end, a_host, atol=0.002)
 print('本次端到端延迟(ms):', elapsed_ms, '纯计算计时中位数(ms):', record['median_ms'])''',source=TORCH_DOC)

SCORES='''name,class,course,score
Lin,A,Python,88
Chen,A,Python,72
Wang,A,Python,55
Zhou,B,Python,95
Li,B,Python,80
Wu,B,Python,62
Lin,A,Python,88
Missing,A,Python,
Invalid,B,Python,bad
Outside,B,Python,120
'''

def generate(destination):
    destination=pathlib.Path(destination);destination.mkdir(parents=True,exist_ok=True)
    manifest=[]
    for item in LESSONS:
        folder=destination/item['key'];(folder/'data').mkdir(parents=True,exist_ok=True)
        cells=[]
        def md(text):cells.append(dict(cell_type='markdown',id=uuid.uuid4().hex[:8],metadata={},source=text.splitlines(True)))
        def code(text):
            lines=text.strip('\n').splitlines()
            if lines and lines[0] and not lines[0][0].isspace():
                margin=min([len(line)-len(line.lstrip()) for line in lines[1:] if line.strip()] or [0])
                if margin:lines=[lines[0]]+[line[margin:] for line in lines[1:]]
            text=textwrap.dedent('\n'.join(lines)).strip()+'\n';compile(text,item['key'],'exec')
            cells.append(dict(cell_type='code',id=uuid.uuid4().hex[:8],metadata={},source=text.splitlines(True),execution_count=None,outputs=[]))
        md('# '+item['title']+'\n\n**学习目标**\n\n'+'\n'.join('- '+g for g in item['goals'])+f"\n\n建议用时：{item['minutes']} 分钟。计算后端：**{item['backend']}**。所有依赖已预置，不执行联网安装。\n\n按顺序运行代码，先观察结果再完成练习。输出位于个人实例的 outputs 目录。完成后点击平台“保存实验”；再次进入会保留自己的文件和进度。")
        for index,(title,explanation,program) in enumerate(item['sections'],1):
            md(f'## {index}. {title}\n\n{explanation}');code(program)
        md('## 课堂练习\n\n'+item['exercise']+'\n\n请先自己尝试，再运行下方参考实现与自检。');code(item['solution'])
        md('## 实验记录与拓展\n\n1. 记录你修改的输入、实际输出和遇到的问题。\n2. 增加一个边界条件并解释检查结果。\n3. 点击“保存实验”，结束后重新进入，检查代码、输出和生成文件是否保留。\n\n'+('[参考资料]('+item['source']+')' if item['source'] else '参考资料：Python 3.9 标准库文档。'))
        notebook=dict(cells=cells,metadata=dict(kernelspec=dict(name='python3',display_name='Python 3.9 开发环境',language='python'),language_info=dict(name='python',version='3.9')),nbformat=4,nbformat_minor=5)
        (folder/'main.ipynb').write_text(json.dumps(notebook,ensure_ascii=False,indent=1),encoding='utf-8')
        script='\n\n'.join(''.join(c['source']) for c in cells if c['cell_type']=='code')
        (folder/'lesson.py').write_text(script,encoding='utf-8')
        if item['key']=='acl-memory':
            compile(ACL_MEMORY_WORKER,'acl_memory_worker.py','exec')
            (folder/'acl_memory_worker.py').write_text(ACL_MEMORY_WORKER,encoding='utf-8')
        (folder/'data/scores.csv').write_text(SCORES,encoding='utf-8')
        (folder/'data/数据说明.txt').write_text('虚构教学数据：10 行，包含 1 条重复、2 条无效分数和 1 条越界分数；清洗后应保留 6 行。\n',encoding='utf-8')
        (folder/'README.md').write_text('# '+item['title']+'\n\n请从 main.ipynb 开始，按顺序运行全部单元格。\n后端：'+item['backend']+'。示例数据、练习、参考实现及结果自检均已提供。\n',encoding='utf-8')
        manifest.append({k:item[k] for k in ['key','title','group','backend','npu','goals','source','minutes']})
    (destination/'课程目录.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2),encoding='utf-8')
    return manifest

if __name__=='__main__':
    import sys
    manifest=generate(sys.argv[1] if len(sys.argv)>1 else pathlib.Path(__file__).parent/'curriculum-assets')
    print('Generated',len(manifest),'offline lessons')
