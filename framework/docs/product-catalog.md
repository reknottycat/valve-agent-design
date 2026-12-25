# WF-001　产品目录层（产品管理）

产品目录层用三级对象登记阀门分类、产品系列和规格/型号，供产品管理模块查询与后续复用。当前只有 DN200 种子目录，不做 UI、模型库、零部件库，也不修改任何工程结论。

目录、条目和工程字段的 `CONFIRMED` 只表示该条记录在当前来源中可复核，不是设计批准、制造放行或标准适用确认。全部目录保留 `HOLD` / `UNKNOWN` / `NO_TRANSFER`。

## 对象

顶层文件 `inputs/product-catalog-20261223/catalog.json` 由 `tools/product-catalog.schema.json` 约束：

| 对象 | 位置 | 关键字段 |
| --- | --- | --- |
| Catalog | 根对象 | `schema`=`product-catalog/1`、`version`=1、`catalog_id`、`revision`、`status`、`transfer`=`NO_TRANSFER`、`basis`、`evidence`、`standards`、`families`、`series`、`specs` |
| Evidence | `evidence[]` | `id`、`path`（工作区相对路径）、`locator`、`sha256` |
| Standard | `standards[]` | `id`、`designation`、`standard_id`、`status`、`basis`、`evidence` |
| Claim | 对象 / 字段的取值 | `value`、`unit`、`status`、`basis`、`evidence` |
| ProductFamily | `families[]` | `id`、`kind`=`ProductFamily`、`name`(Claim)、`status`、`basis`、`evidence`、`standard_refs` |
| ProductSeries | `series[]` | `id`、`kind`=`ProductSeries`、`family_id`、`name`(Claim)、`status`、`basis`、`evidence`、`standard_refs` |
| ProductSpec | `specs[]` | `id`、`kind`=`ProductSpec`、`series_id`、`configuration_product_id`、`name`(Claim)、`status`、`basis`、`evidence`、`standard_refs`、`fields` |

`ProductSpec.fields` 必填六项，每项都是 Claim：

- `designation`：图号/型号标识
- `nominal_diameter`：公称通径（`DN200` 是公称通径标识，不换算为实测内径）
- `nominal_pressure`：公称压力/压力标记
- `design_pressure`：设计压力
- `temperature_range`：温度范围
- `material`：材料牌号/状态

状态枚举统一为 `CONFIRMED`、`DERIVED`、`ASSUMED`、`HOLD`、`UNKNOWN`、`STALE`。

## 校验规则

校验器 `tools/product_catalog.py` 只用 Python 标准库：

1. 严格读取 JSON：拒绝重复键、非有限数值和未配对代理字符。
2. 按 `product-catalog.schema.json` 校验对象、必填字段、枚举、类型、数组唯一性与多余字段。
3. 每类对象 `id` 唯一；`specs` 的 `id` 在目录内唯一（因此同一系列内也唯一）。
4. 所有引用必须可解析：`series.family_id`、`spec.series_id`、各对象的 `standard_refs`、对象/字段/标准内的 `evidence`。
5. 有 `root` 且启用文件核验时：证据 `path` 必须是干净的相对 POSIX 路径，不得越出根目录或为符号链接；文件必须存在且 `sha256` 与记录一致。
6. Claim 规则：
   - `UNKNOWN` / `HOLD` 时 `value` 与 `unit` 必须为 `null`，不得塞入近似值、默认值或临时估算。
   - 非 `UNKNOWN` / `HOLD` 时必须有非空 `value`；`null` 不能标成 `CONFIRMED` / `DERIVED`。
   - 每条 Claim 都必须有非空 `basis` 和至少一条存在的 `evidence` 引用。
7. 对象状态为 `CONFIRMED` / `DERIVED` 时，其 `name` 与全部 `fields` Claim 只能是 `CONFIRMED` / `DERIVED`；存在 `HOLD`、`UNKNOWN`、`ASSUMED`、`STALE` 字段时拒绝，防止把 HOLD 直接改写成 CONFIRMED。
8. 校验器只读，不修改目录、证据或工程文件；它证明的是结构、引用与来源指纹，不证明 Claim 的工程真值或标准适用性。

## 命令行与查询

在 `framework` 目录运行：

```sh
python3 -B tests/test_product_catalog.py
python3 -B tools/product_catalog.py ../../../product-catalog-20261223/catalog.json
python3 -B tools/product_catalog.py ../../../product-catalog-20261223/catalog.json --kind spec --id DN200
```

校验成功退出 0，打印 `PRODUCT_CATALOG_VALID ... NO_TRANSFER`；失败退出 2，逐条打印 `CODE JSON路径: 详情`。`--root` 可显式指定工作区根；省略时从目录文件路径向上寻找同时含 `inputs/` 与 `outputs/` 的工作区根。`--no-verify-files` 只跳过磁盘文件存在性与摘要核验，不跳过结构和引用校验。

Python 查询函数：`load`、`validate`、`find_family`、`find_series`、`find_spec`、`query`。`validate` 返回 `(code, json_path, detail)` 列表；`load` 失败抛 `CatalogError`，其 `issues` 为同一列表。

## DN200 种子口径

| 项 | 当前记录 |
| --- | --- |
| Family | `FAM-MARINE-CHECK-CUTOFF`，名称「船用止回截止阀」`CONFIRMED`（分类名称来源，不是批准） |
| Series | `SER-522-35.4179`，由注册图号派生的登记 id；正式系列名 `UNKNOWN`、`value=null` |
| Spec | `id=DN200` 且 `configuration_product_id=DN200`，对齐配置图 Product 节点 `DN200`；整体 `HOLD / NO_TRANSFER` |
| 已登记事实 | 图号 `522-35.4179СБ`、公称通径 `DN200`、配置图 Product 名称「DN200 局部试配，软密封方向」 |
| 未决字段 | 公称压力 `HOLD`（Ру 6 与 ГОСТ 1536-76 的 Ру 6,3 矛盾）、设计压力 `HOLD`、温度范围 `UNKNOWN`（仅有研究工况）、材料 `HOLD`（仅标青铜，无牌号/状态/证书） |
| 标准引用 | `STD-GOST-1536-76`，`standard_id=GOST-1536-76`，`HOLD`（身份已登记，压力档与本阀适用性未确认） |
| 证据 | 配置图、`valve-agent-design/README.md`、`dn200-engineering/wf003/推进计划.md`、标准源登记、`AC-VALVE-001.json`、SSOT 方案，均带路径、定位与文件摘要 |

## 如何新增 Family / Series / Spec

1. 先查已有对象，避免重复 `id`；为每条新事实在 `evidence[]` 添加真实来源（工作区相对路径、定位、当前文件 SHA-256）。不要用本目录或推导文案充当原始来源。
2. 需要标准引用时，在 `standards[]` 登记 `designation`、`standard_id`、`status`、`basis` 与证据；未确认适用性写 `HOLD`。
3. 在 `families[]` 新增 Family，填 `id`、`kind=ProductFamily`、`name` Claim、`status`、`basis`、`evidence`、`standard_refs`。
4. 在 `series[]` 新增 Series，`family_id` 指向已存在的 Family，填 `name` Claim 与对象状态；系列名缺失时用 `value=null`、`status=UNKNOWN`，在 `basis` 说明缺口。
5. 在 `specs[]` 新增 Spec，`series_id` 指向已存在 Series，`id` 与配置图 Product 节点对齐，`configuration_product_id` 写实际 Product id；填六项 `fields`，未知值保持 `value=null`、`unit=null`，按缺口性质标 `UNKNOWN` 或 `HOLD` 并写明依据与证据。不要用 0、近似值、相邻型号或默认值补齐。
6. 对象整体如含 `HOLD` / `UNKNOWN` 字段，对象 `status` 不得写 `CONFIRMED` / `DERIVED`。完成后运行校验与测试；任何失败先修来源、引用或状态，不要放宽枚举或伪造证据。
