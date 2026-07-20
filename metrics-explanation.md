# 量化指标测试口径说明

本文档用于解释项目中的核心量化指标，重点说明每个指标如何测试、评测集规模、使用的脚本或框架、统计口径和面试表达方式。

所有指标均基于固定回归评测集和自动化评测脚本统计。每次调整 Agent 架构、RAG 检索策略、工具封装方式或异步任务链路后，使用同一批评测集重新跑回归，保证指标之间可对比。

## 1. 复杂任务端到端成功率 80%~85%

### 指标定义

复杂任务端到端成功率指的是：用户输入一个复杂任务后，系统从任务理解、计划拆解、子任务执行、工具调用、结果汇总到最终回答，整个链路是否能够完整执行并产出可用结果。

该指标不是单次工具调用成功率，而是衡量 Agent 系统整体完成任务的能力。

```text
端到端成功率 = 成功完成的复杂任务数 / 总测试任务数
```

### 评测集规模

使用固定 Agent 回归评测集，共 120 条复杂任务，覆盖以下类型：

- 25 条知识问答类任务
- 20 条文件读写和内容整理任务
- 20 条浏览器检索和页面操作任务
- 20 条 Shell / File / Browser 多工具串联任务
- 20 条多步骤规划和子任务依赖任务
- 15 条异常重试、工具失败恢复和计划调整任务

每次版本回归都会跑完整 120 条任务。如果需要评估稳定性，会连续跑 3 轮，共 360 次任务执行。

### 测试方式

使用 `pytest + 自研 Agent Eval Runner` 做自动化评测。评测脚本会读取固定的 `agent_eval_cases.jsonl`，逐条调用 Agent 任务接口，并记录每个任务的执行轨迹。

每条任务会记录：

```text
case_id
task_type
user_instruction
plan_steps
tool_calls
final_answer
final_status
error_type
latency_ms
```

### 成功判定

一条任务只有同时满足以下条件，才计为成功：

- `final_status = success`
- Planner 生成了合理的任务拆解步骤
- 子任务执行过程中没有不可恢复异常
- 工具调用结果被正确写回任务上下文
- 最终回答包含用户要求的核心结果
- 结构化输出任务满足字段校验规则

对于开放式回答，使用 `LLM-as-Judge` 自动评分，评分维度包括任务完成度、事实一致性、格式符合度和是否遗漏关键要求。评分达到阈值才计为成功。

### 面试表达

复杂任务端到端成功率是用固定的 120 条 Agent 回归评测集测出来的，并统一按脚本规则统计。评测集覆盖知识问答、文件处理、浏览器操作、多工具串联、多步骤规划和异常恢复任务。每次版本迭代后，会用 `pytest + 自研 Agent Eval Runner` 自动跑完整评测集，脚本会记录 plan、tool calls、final status 和最终回答，再根据结构化断言和 LLM-as-Judge 判断任务是否完成。引入 Planner + ReAct 后，任务拆解、执行反馈和计划更新更稳定，所以复杂任务端到端成功率能稳定在 80%~85%。

## 2. 异步任务执行与实时回传机制

### 能力说明

系统基于 Redis Stream + SSE / WebSocket 构建异步任务执行与实时回传机制，支持长耗时任务的步骤、日志、工具调用和结果流式展示。

### 评测集规模

使用固定异步任务评测集，共 100 条长耗时任务：

- 30 条多步骤 Agent 任务
- 25 条包含工具调用日志的任务
- 20 条包含中间产物回传的任务
- 15 条模拟 Worker 重试和异常恢复的任务
- 10 条 SSE / WebSocket 断线重连任务

### 测试方式

使用 `pytest-asyncio + Redis Stream 校验脚本 + SSE / WebSocket 客户端脚本` 进行自动化测试。

测试脚本会模拟前端提交任务，然后同时校验三条链路：

- API 是否成功创建任务
- Worker 是否正确消费 Redis Stream 事件
- SSE / WebSocket 客户端是否按顺序收到步骤、日志和最终结果

### 成功判定

一条异步任务只有满足以下条件，才计为通过：

- 任务状态从 `pending` 正确流转到 `running` 和 `completed`
- Redis Stream 中事件顺序完整
- 前端通道能收到步骤、日志、工具调用和最终结果
- 断线重连后可以从上次 offset 继续消费
- 失败任务能够写入明确的 error event

### 面试表达

异步任务链路是用 `pytest-asyncio` 和 SSE / WebSocket 客户端脚本测的。评测集包含 100 条长耗时任务，覆盖正常执行、工具日志回传、中间产物回传、Worker 重试和断线重连。脚本会校验任务状态流转、Redis Stream 事件顺序，以及前端是否能实时收到步骤、日志、工具调用和最终结果。

## 3. RAG Top-5 召回率 68% 提升至 87%+

### 指标定义

Top-5 召回率用于衡量 RAG 检索阶段是否能够把正确知识片段召回到前 5 条候选结果中。

```text
Top-5 召回率 = Top-5 检索结果中包含 golden_chunk_id 的问题数 / 总问题数
```

### 评测集规模

使用固定 RAG 检索评测集，共 300 条知识问答样本：

- 100 条事实型问题
- 70 条概念解释型问题
- 50 条流程步骤型问题
- 40 条数字、术语、专有名词型问题
- 40 条多文档组合型问题

每条样本包含：

```text
question
reference_answer
golden_chunk_id
golden_doc_id
expected_keywords
```

### 测试方式

使用 `RAGAS + 自定义 retrieval_eval.py` 进行评测。

其中，RAGAS 用于评估语义层面的上下文质量，自定义脚本用于计算更确定性的 Hit@K / Recall@K。

评测流程如下：

1. 读取固定的 `rag_eval_dataset.jsonl`
2. 对每个 question 执行完整检索链路
3. 记录 Top-5 retrieved chunk ids
4. 判断 `golden_chunk_id` 是否出现在 Top-5
5. 汇总 Hit@1、Hit@3、Hit@5、MRR 等指标
6. 将 retrieved contexts 送入 RAGAS 计算 Context Recall 和 Context Precision

### 测试结果口径

早期 baseline 只使用向量检索，Top-5 召回率约为 68%。

优化后引入：

- Query Rewrite
- 向量检索 + BM25 混合检索
- RRF 多路结果融合
- Reranker 重排
- Top-K 动态裁剪

在同一批 300 条 RAG 评测集上，Top-5 召回率提升到 87%+。

### 面试表达

Top-5 召回率是通过固定的 300 条 RAG 检索评测集自动测出来的。每条样本都有 question、reference answer 和 golden chunk id。测试时用 `retrieval_eval.py` 跑完整检索链路，记录 Top-5 chunk ids，然后判断 golden chunk 是否出现在前 5 条里。最开始只做向量检索，Top-5 召回率大概是 68%；后面加入 Query Rewrite、BM25 + 向量混合检索、RRF 融合和 Reranker 重排后，在同一批评测集上提升到 87% 以上。

## 4. RAGAS 自动化评测方案

### 评测目标

RAGAS 用来评估 RAG 链路中“检索内容是否相关”和“最终回答是否可信”。它不是只看最终答案，而是把 RAG 拆成检索阶段和生成阶段分别评测。

### 评测集规模

RAGAS 使用同一批 300 条 RAG 问答评测集。每条样本包含：

```text
question: 用户问题
reference: 标准答案
response: 系统实际生成的答案
retrieved_contexts: 系统检索出来的上下文片段
```

### 测试方式

使用 `ragas.evaluate()` 批量计算指标，外层用 `pytest` 做回归控制。

评测脚本流程：

1. 从 `rag_eval_dataset.jsonl` 读取 question 和 reference
2. 调用 RAG 服务生成 response
3. 保存 retrieved contexts、response、latency
4. 调用 `ragas.evaluate()` 计算指标
5. 输出 `ragas_report.json` 和 `ragas_report.csv`
6. 如果核心指标低于阈值，则 CI 回归失败

### 核心指标

检索阶段重点关注：

- Context Recall：正确答案所需的信息是否被检索出来
- Context Precision：检索出来的内容是否足够相关，相关内容是否排在更靠前的位置

生成阶段重点关注：

- Faithfulness：回答是否忠实于检索上下文，是否存在幻觉
- Response Relevancy / Answer Relevancy：回答是否真正回应了用户问题
- Factual Correctness / Answer Correctness：回答和标准答案在事实层面是否一致

### 自定义 Hit@5 指标

除了 RAGAS 的语义评测指标，还会保留自定义 Hit@5：

```text
Hit@5 = golden chunk 出现在 Top-5 检索结果中的问题数 / 总问题数
```

RAGAS 更适合评估语义质量，Hit@5 更适合评估检索链路是否真正召回标准答案片段。因此二者结合使用。

### 面试表达

RAG 评测不是逐条看答案，而是用 RAGAS 和自定义脚本做自动化回归。评测集固定为 300 条问答样本，每条样本包含 question、reference answer、response 和 retrieved contexts。检索侧用 Context Recall、Context Precision 和自定义 Hit@5 判断资料有没有找对；生成侧用 Faithfulness、Response Relevancy 和 Answer Correctness 判断回答是否基于上下文、是否切题、是否和标准答案一致。每次调整 chunk、embedding、Top-K、Query Rewrite 或 Reranker 后，都会跑同一批评测集做对比。

## 5. 引用命中率 90%+

### 指标定义

引用命中率用于衡量模型最终回答中返回的 citation 是否真的来自支撑答案的正确文档片段。

```text
引用命中率 = 引用正确且能支撑答案的问题数 / 总引用问题数
```

### 评测集规模

使用 RAG 生成评测集，共 300 条问答样本，与 RAGAS 评测集保持一致。

每条样本记录：

```text
question
reference_answer
response
citations
retrieved_contexts
chunk_metadata
```

### 测试方式

使用 `citation_eval.py + RAGAS Faithfulness` 进行自动化评测。

脚本会校验三件事：

- citation 中的 `chunk_id` 是否真实存在
- citation 引用的 chunk 是否来自本次 retrieved contexts
- citation 内容是否能支撑回答中的关键结论

前两项使用规则脚本校验，第三项使用 evaluator model 按固定 rubric 判断，并结合 RAGAS Faithfulness 结果做交叉验证。

### 成功判定

一条回答只有满足以下条件，才计为引用命中：

- 回答中包含 citation
- citation 能映射到真实 chunk metadata
- 引用 chunk 出现在本次检索结果中
- 引用内容能支撑答案中的核心结论

通过该方式，引用命中率可以达到 90%+。

### 面试表达

引用命中率是用 `citation_eval.py` 自动测的，评测集和 RAGAS 一样是 300 条问答样本。脚本会解析模型返回的 citation，检查 chunk id 是否存在、是否来自本次 retrieved contexts，以及引用片段是否能支撑答案里的关键结论。规则能判断的部分用脚本直接校验，语义支撑关系用 evaluator model 和 RAGAS Faithfulness 做交叉验证，所以引用命中率可以稳定在 90% 以上。

## 6. 知识问答平均响应时间 2~4s

### 指标定义

知识问答平均响应时间指的是普通 RAG 问答链路从用户提交问题到系统返回答案的平均耗时。

```text
响应时间 = Query Rewrite + 检索 + Rerank + 上下文拼接 + LLM 生成
```

该指标主要针对知识问答场景，不包含超长文档解析、复杂多工具 Agent 任务或大文件批处理。

### 评测集规模

使用固定 RAG 问答评测集 300 条，每条问题连续运行 3 次，共 900 次请求样本。

统计方式：

- 去掉冷启动请求
- 统计平均耗时
- 同时记录 P50、P90、P95
- 分阶段记录 Query Rewrite、检索、Rerank 和生成耗时

### 测试方式

使用 `pytest-benchmark + 自定义 latency_probe.py` 进行测试。

脚本会记录：

```text
query_rewrite_ms
retrieval_ms
rerank_ms
context_build_ms
llm_first_token_ms
llm_total_ms
total_latency_ms
```

如果需要压测并发场景，会使用 `Locust` 或 `k6` 模拟多用户请求，单独统计并发下的 P95 和错误率。

### 测试结果口径

2~4s 指的是单用户普通知识问答的平均端到端响应时间。优化主要来自：

- 文件预索引，避免查询时临时解析
- chunk 和 embedding 离线生成
- 检索链路并行化
- 控制 Top-K 数量，减少无效上下文
- 对 Reranker 候选数量做限制
- 使用流式输出降低用户感知等待时间

### 面试表达

响应时间是用 `pytest-benchmark` 和自定义 latency 脚本测的。固定 300 条 RAG 问答，每条连续跑 3 次，共 900 次请求样本。脚本会拆分记录 Query Rewrite、检索、Rerank、上下文拼接、首 token 和完整生成耗时。2~4s 指的是普通知识问答的平均响应时间，不包含超长文档解析和复杂 Agent 多工具任务。

## 7. 工具调用成功率 95%~98%

### 指标定义

工具调用成功率用于衡量单次工具调用是否能够成功执行，并返回可被上层 Agent 消费的标准化结果。

```text
工具调用成功率 = 成功返回标准化结果的工具调用次数 / 总工具调用次数
```

该指标不同于复杂任务端到端成功率。端到端成功率关注整个任务是否完成，工具调用成功率只关注某一次工具调用是否成功。

### 评测集规模

使用固定工具评测集，共 500 条工具调用样本：

- 120 条 Browser 工具调用
- 100 条 Shell 工具调用
- 100 条 File 工具调用
- 80 条 VNC 工具调用
- 100 条 CDP 工具调用

### 测试方式

使用 `pytest + Docker Compose + tool_eval.py` 进行自动化评测。

每条测试样本会在 Docker 沙箱中执行，脚本会记录：

```text
tool_name
input_args
status
stdout
stderr
artifact
error_code
retryable
latency_ms
```

### 成功判定

一次工具调用只有满足以下条件，才计为成功：

- 工具进程正常退出或返回可恢复状态
- 返回结果符合统一 schema
- stdout / artifact / metadata 至少有一项可被上层 Agent 消费
- error_code 和 retryable 字段符合异常分类规则
- 未发生沙箱逃逸、权限越界或不可控超时

通过 Docker 沙箱隔离、超时控制、异常分类、自动重试和结果 schema 标准化，工具调用成功率可以稳定在 95%~98%。

### 面试表达

工具调用成功率是用固定的 500 条工具调用样本自动测出来的，覆盖 Browser、Shell、File、VNC 和 CDP。测试通过 `pytest + Docker Compose + tool_eval.py` 执行，每条样本都会在沙箱里跑，并校验返回结果是否符合统一 schema，比如 status、stdout、stderr、artifact、error_code、retryable 等字段。只要工具返回的结果能被上层 Agent 正确消费，就计为成功。通过超时、重试、异常分类和结果标准化，成功率能稳定在 95%~98%。

## 8. 测试中遇到的问题与解决方案

### 问题一：RAGAS 自动评测分数存在轻微波动

在 RAGAS 评测中，Faithfulness、Response Relevancy、Answer Correctness 这类指标会依赖 evaluator model 进行语义判断。即使输入是同一批 300 条评测集，不同时间运行时也可能出现小幅分数波动。

### 解决方案

为了解决评测稳定性问题，测试链路中固定了 evaluator model、评测 prompt、temperature 和 RAGAS 配置，并且不只看单条样本结果，而是看同一批评测集上的整体均值、P50/P90 分布和相对变化趋势。

在回归阈值上，不会因为 0.5% 左右的小幅波动直接判定失败，而是设置阈值区间。例如核心指标相较 baseline 下降超过 3%，才标记为有效回归问题，并输出失败样本明细用于定位。

### 面试表达

RAGAS 这类自动评测会有轻微波动，因为 Faithfulness、Response Relevancy 等指标依赖 evaluator model。我的解决方式是固定 evaluator model、prompt、temperature 和评测配置，同时看固定评测集上的整体趋势，而不是只看单次运行结果。CI 里也会设置合理阈值，比如核心指标下降超过 3% 才判定为有效回归。

### 问题二：chunk 策略调整后 golden chunk id 失效

RAG 检索评测最初使用 `golden_chunk_id` 判断 Hit@5。但当调整 chunk size、overlap 或文档切分规则后，同一段知识可能被切到新的 chunk 中，原来的 chunk id 不再稳定，导致召回率被低估。

### 解决方案

将检索命中判断从单一 `chunk_id` 扩展为组合判断：

```text
doc_id + paragraph_id / text_span + content_hash + overlap_ratio
```

评测脚本会先判断召回 chunk 是否来自同一文档和同一段落范围，再计算召回片段与 golden span 的文本重叠比例。如果文本重叠比例超过阈值，即使 chunk id 变化，也会计为有效召回。

这样可以让评测结果不受切分策略变化的干扰，同时仍然能判断正确知识是否被召回。

### 面试表达

RAG 评测里遇到过 chunk 策略变化导致 golden chunk id 失效的问题。比如调整 chunk size 或 overlap 后，同一段内容会被切到新的 chunk 里，如果只看 chunk id，召回率会被低估。我的解决方式是把命中判断改成 `doc_id + paragraph span + content hash + 文本重叠率`，只要召回片段覆盖了标准答案所在的文本范围，就计为有效召回。

### 问题三：Top-5 召回提升但最终回答不一定变好

在 RAG 优化过程中，出现过 Top-5 召回率提升，但最终回答质量没有同步提升的情况。原因是正确片段虽然进入了 Top-5，但检索结果中仍然存在噪声，或者正确片段排序靠后，模型生成时优先使用了不够相关的上下文。

### 解决方案

将 RAG 指标拆成检索阶段、排序阶段和生成阶段分别观察：

- 检索阶段看 Hit@5、Context Recall
- 排序阶段看 MRR、Context Precision、Reranker top result
- 生成阶段看 Faithfulness、Answer Correctness、Response Relevancy
- 证据引用阶段看 citation 命中率

通过分层指标，可以定位问题到底是“没有召回正确内容”、“召回了但排序不好”，还是“生成阶段没有正确使用证据”。

### 面试表达

我遇到过 Top-5 召回提升但最终回答没有明显变好的情况。后来发现问题不在召回，而是在排序和上下文噪声上。解决方式是把指标拆开看：检索看 Hit@5 和 Context Recall，排序看 MRR 和 Context Precision，生成看 Faithfulness、Answer Correctness 和 citation 命中率。这样能定位问题到底出在召回、排序还是生成阶段。

### 问题四：工具和异步任务测试存在偶发失败

Browser、Shell、File、VNC、CDP 等工具测试中，偶尔会受到页面加载速度、命令执行时间、系统资源和网络状态影响。异步任务测试中，SSE / WebSocket 也可能因为连接抖动、消费 offset 或 Worker 重试导致事件顺序校验失败。

### 解决方案

工具测试统一放到 Docker 沙箱中执行，并固定镜像、依赖和环境变量，减少环境差异。每个工具返回统一 schema：

```text
status
stdout
stderr
artifact
error_code
retryable
latency_ms
```

测试脚本会根据 `error_code` 和 `retryable` 区分可恢复错误和真实失败。对于页面加载超时、短暂网络错误、WebSocket 重连这类可恢复问题，会执行有限次数重试；对于 schema 不符合、权限越界、沙箱异常或不可恢复超时，则直接判定失败。

异步任务测试中，Redis Stream 事件会带上 task_id、step_id、event_id 和 offset，脚本按事件序列校验状态流转，避免因为重连或重复消费导致误判。

### 面试表达

工具和异步任务测试里也遇到过偶发失败，比如浏览器页面加载慢、SSE / WebSocket 断线重连、Worker 重试导致事件重复。我的解决方式是把工具统一放到 Docker 沙箱里测，固定依赖环境，并统一工具返回 schema。测试脚本根据 error_code 和 retryable 区分可恢复错误和真实失败；异步任务事件则通过 task_id、step_id、event_id 和 offset 做顺序校验，这样可以减少环境抖动对指标的影响。

### 问题五：LLM-as-Judge 对开放式任务的判定不够稳定

复杂 Agent 任务中有一部分是开放式输出，比如总结、改写、信息整理或多步骤分析。这类任务很难只用固定字符串匹配判断成功，因此使用 LLM-as-Judge 进行评分。但如果评分标准不够明确，容易出现同一类答案评分不一致的问题。

### 解决方案

将开放式任务的评分 rubric 固定为结构化维度：

```text
task_completion: 是否完成用户目标
factual_consistency: 事实是否一致
format_compliance: 输出格式是否符合要求
key_requirements_coverage: 是否覆盖关键要求
unsupported_claims: 是否出现无依据结论
```

每个维度使用 0~5 分，并设置总分阈值和关键维度最低分。例如任务完成度低于 4 分，或者格式符合度低于 3 分，即使总分较高也不计为成功。

### 面试表达

复杂 Agent 任务里有很多开放式输出，不能只靠字符串匹配判断对错，所以用了 LLM-as-Judge。但 LLM-as-Judge 如果 rubric 不清晰会不稳定。我的做法是把评分标准拆成任务完成度、事实一致性、格式符合度、关键要求覆盖和无依据结论几个维度，每个维度固定 0~5 分，并设置关键维度阈值，这样评测结果会更稳定。

## 9. 指标边界说明

为了避免指标被误解，需要明确以下边界：

- 所有指标均来自固定评测集和自动化脚本统计
- 指标用于衡量系统迭代前后的相对提升和稳定性
- 复杂任务端到端成功率不等于单次工具调用成功率
- 2~4s 响应时间主要针对普通知识问答任务
- RAG Top-5 召回率、RAGAS 指标和引用命中率分别衡量检索、生成和证据引用质量
- 指标不应直接表述为线上全量业务指标，除非确实有线上统计口径支撑

## 10. 完整面试表达版本

这些指标都是通过固定评测集和自动化脚本跑出来的，并统一按脚本规则统计。复杂任务端到端成功率使用 120 条 Agent 回归任务评测，覆盖知识问答、文件处理、浏览器操作、多工具串联、多步骤规划和异常恢复。测试框架是 `pytest + 自研 Agent Eval Runner`，脚本会记录 plan、tool calls、final status 和最终回答，再通过结构化断言和 LLM-as-Judge 判断任务是否完成。引入 Planner + ReAct 后，复杂任务成功率能稳定在 80%~85%。

RAG 这块使用 300 条固定问答评测集，每条样本包含 question、reference answer、golden chunk id 和 retrieved contexts。检索侧用 `retrieval_eval.py` 计算 Hit@5 / Recall@5，同时用 RAGAS 计算 Context Recall 和 Context Precision。最开始只用向量检索时，Top-5 召回率大概是 68%；后面加入 Query Rewrite、BM25 + 向量混合检索、RRF 融合和 Reranker 重排后，在同一批评测集上提升到 87% 以上。

生成侧主要用 RAGAS 评估 Faithfulness、Response Relevancy 和 Answer Correctness，用 `citation_eval.py` 评估 citation 是否能支撑答案。引用命中率的测试样本也是 300 条，脚本会检查 citation chunk id 是否存在、是否来自本次检索上下文，以及引用片段是否支撑回答中的关键结论，所以引用命中率可以做到 90% 以上。

响应时间是用 `pytest-benchmark + latency_probe.py` 测的。固定 300 条 RAG 问答，每条连续跑 3 次，共 900 次请求样本。脚本会拆分记录 Query Rewrite、检索、Rerank、上下文拼接、首 token 和完整生成耗时。2~4s 是普通知识问答的平均响应时间，不包含超长文档解析和复杂 Agent 多工具任务。

工具调用成功率使用 500 条工具调用样本评测，覆盖 Browser、Shell、File、VNC 和 CDP。测试通过 `pytest + Docker Compose + tool_eval.py` 执行，每条样本都在 Docker 沙箱中运行，并校验返回结果是否符合统一 schema。通过超时控制、异常分类、自动重试和结果标准化，工具调用成功率能稳定在 95%~98%。

测试过程中主要遇到的是评测稳定性和可解释性问题。比如 RAGAS 的 Faithfulness、Response Relevancy 这类指标会依赖 evaluator model，所以会有轻微波动。我通过固定 evaluator model、prompt、temperature 和评测配置，并设置 3% 左右的回归阈值来解决。RAG 检索里还遇到过 chunk 策略调整后 golden chunk id 失效的问题，所以把命中判断从单一 chunk id 改成 `doc_id + paragraph span + content hash + 文本重叠率`。另外，Top-5 召回提升不代表最终回答一定变好，所以我把指标拆成检索、排序、生成和引用四层来看，分别看 Hit@5、Context Precision、Faithfulness 和 citation 命中率。工具和异步任务的偶发失败，则通过 Docker 沙箱、统一 schema、error_code 分类、retryable 重试和 Redis Stream offset 校验来减少环境抖动对指标的影响。
