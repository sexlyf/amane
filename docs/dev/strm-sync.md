# STRM 同步任务

> 页面: \`web/src/routes/strm-sync-tasks.tsx\`; API: \`src/amane/api/routes/strm_sync.py\`; 执行器: \`src/amane/scheduler/strm_sync.py\`.

## 配置与持久化

任务配置保存在数据目录的 \`strm_sync_tasks.json\` 中, 与数据库迁移分离. 每个任务包含名称、一个或多个源目录、一个目标目录、静默时间、执行模式、自动执行开关、最后成功同步文件时间与最近错误.

源目录逐个添加, 每个目录只监听第一层, 不递归子目录; 只处理 \`.strm\` 文件. 目录通过现有本地路径校验, 不接受 UNC / Windows 设备路径. 自动模式在文件系统通知后按任务静默时间防抖; 手动模式不注册监听, 但仍可立即执行.

静默时间接受秒 / 分钟 / 小时, 例如 \`30s\`、\`2m\`、\`1h\`.

## 批次与队列

文件修改时间按 epoch 分钟分组, 秒数不参与分组. 完整年月日、时、分参与排序, 批次从旧到新进入一个全局 FIFO 队列. 一个批次内最多并发复制 16 个 STRM 文件; 同一任务的较新批次必须等较旧批次完成.

批次失败时, 取消该任务尚未执行的队列项, 持久化错误并关闭该任务的自动执行; 队列中其它任务继续运行. 只有该任务后续一次完整成功运行才清除错误. 失败运行不更新最后文件时间.

最后文件时间以本地时区 ISO 时间保存, 精确到分钟; 界面格式化为 \`YYYY/MM/DD H:mm\` 的 24 小时制.

## API

- \`GET /api/strm-sync/tasks\`
- \`POST /api/strm-sync/tasks\`
- \`PATCH /api/strm-sync/tasks/{task_id}\`
- \`DELETE /api/strm-sync/tasks/{task_id}\`
- \`POST /api/strm-sync/tasks/{task_id}/auto\`
- \`POST /api/strm-sync/tasks/{task_id}/run\`

任务状态由接口轮询返回: \`idle\`、\`queued\`、\`running\`、\`failed\`. 自动执行开关不影响手动执行.
