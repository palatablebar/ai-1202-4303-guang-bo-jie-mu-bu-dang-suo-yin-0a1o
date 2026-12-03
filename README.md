> 本地环境准备见 [RUNNING.md](RUNNING.md)。当前执行环境不提供 Docker，不要先尝试 `docker compose`。

# 广播节目补档索引

档案台编目员处理地方广播补录音轨，服务给出保有完整节目段且有效授权的补录检索签。适用记录、词典及运营事件存放在本地 SQLite 文件中。查询响应包含对象修订号与处置原因。

## 运行与核对

```bash
PYTHONPATH=src python3 -m aircheck demo
python3 -m unittest
```

`demo` 使用临时台账，输出 `normal`、`degraded`、`updated` 与 `restored` 四个阶段。`initial_import.quarantine` 给出异常行号。`versions` 对应本次使用的词典、索引和业务裁决版号。`business_result` 是档案台编目员需要读取的结果。

## 常用命令

```bash
PYTHONPATH=src python3 -m aircheck bootstrap
PYTHONPATH=src python3 -m aircheck status
```

`bootstrap` 把随附数据写入空台账。`find-recording --input 文件` 读取一条 JSON 查询，`import`、`publish`、`rollback`、`signal` 接受同样的输入方式。`--input -` 从标准输入读取。请求结构见 [接口与数据说明](docs/SPEC.md)。

词面核准签位不足时，可在查询里加 `"supplement": true` 开启补召回：服务在当前目录中按询单节目号、时长与复制权补位（即使音轨不含查询词），补位候选与主路径共用 `"verify_budget"` 核验预算，到上限即停、已核准照常发签；目录更新或撤回后每次查询重新改判。`python3 -m aircheck supplement --input 文件` 与 `POST /api/find-recording/supplement` 是强制开启补位的等价入口。完整字段与响应见 [SPEC.md](docs/SPEC.md#补召回与核验预算)，模块与回归编号见 [DEPTH.md](docs/DEPTH.md)。

## 启动服务

```bash
docker compose up -d --build
docker compose exec -T app python3 -m aircheck bootstrap
curl -fsS http://127.0.0.1:18202/healthz
curl -fsS http://127.0.0.1:18202/routes
```

本机可执行 `PYTHONPATH=src python3 -m aircheck serve`。HTTP 维护端点使用环境变量 `SERVICE_OPERATOR_TOKEN`，其他已配置身份使用各自的令牌。示例查询存于 `sample_data/recording-manifest.json` 的 `normal` 字段。测试可用 Python 3.11 自带的 `unittest`，已有 pytest 的环境也可直接执行 `pytest -q`。
