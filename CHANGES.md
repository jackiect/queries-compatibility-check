## 优化TODO

1. [x] 采集时长粒度支持分钟级别：从小时改成分钟
2. [X] 升级python工具链、依赖、aws包等版本
3. [x] 升级 aws cdk 版本以支持 AuroraMysqlEngineVersion.VER_3_10_1
  - 更改目标验证库(临时测试库) validation_db 为 VER_3_10_1 版本
4. [x] 增加 API 接口文档&调试文档
5. [x] 支持跳过验证库 Reader 端点，只验证 Writer，减少复杂度
6. [x] SQL 校验成功的，增加采样打印信息(包含随机采样+写操作全部采样)
7. [x] Lambda 允许公网子网
8. [x] 更改 cdk 运行配置 vpc 为 vpc-xxxx
9. [x] 更改 cdk 运行配置 子网 private_subnets 为 subnet-xxxxx,subnet-yyyyyy,...
10. [x] 更改 cdk 运行配置 子网 public_subnets 为 subnet-xxxxx
11. [x] 更改 cdk 运行配置 keypair 为 <used-keypair>
12. [x] 将包括 cdk 运行语句在内的代码，汇总到 run-cdk.sh 脚本
13. [x] 更新 agent.py 相关日志采集、query预处理收集等逻辑
14. [x] 日志采集上传s3依赖的bucket.grant_read_write改动
15. [x] 任务启动 api 依赖的 traffic_window 参数校验最大值改为 7天（*24 小时）
16. [x] 获取目标数据库 ENI 的方式支持 addresses.association.public-ip
* ~~对于 COM_QUERY 的SQL，执行实际读写操作进行校验~~
18. [x] 产出的报告CSV字段支持更多字段+支持将执行成功但需采样的产出到CSV中
