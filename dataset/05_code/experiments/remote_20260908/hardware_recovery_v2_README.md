# 天衍287恢复窗口执行

本执行器使用目标专属凭据，将冻结的局部消息与QAOA线路送入当前恢复的设备队列。tianyan-287使用TIANYAN287_CONNECTION_KEY；每目标包含1,000条线路，每条1,024 shots，16个worker推进200个五线路批次。账户密钥由受治理运行时加载，版本化工件登记凭据名称。

## 授权与运行身份

[授权Schema](hardware_recovery_v2_schema.json)绑定完整实现SHA、原预制manifest、运行身份、逐目标预算及活动接续凭证。287本次采用USER_AUTHORIZED_METERED_EXECUTION，记录实际SDK计费标志；授权给定线路和shots数量，金额字段为null。176采用ZERO_COST_ONLY。

每次提交前核对实际设备、校准、物理映射、费用依据和15秒资源采样。写入前持久保存提交意图，随后调用一次SDK接口，并保存原始响应和唯一Query ID。查询以既有ID为输入。287的付费投递窗口约束PREPARE和SUBMIT；结果查询沿用授权包的查询截止时间。

[恢复调度器](hardware_recovery_v2.py)同时取得前后活动的调度锁，并核验前活动停止凭证。当前活动接续保持原包、原账本及每批身份。进程声明使用8个CPU槽和4 GiB内存，纳入16槽、24 GiB项目资源池；MALLOC_ARENA_MAX=2控制分配器的地址空间开销。

## 原始测量结果

[离线结果对账器](hardware_result_reconcile_v1.py)读取Query请求、原始响应、提交回执、校准和费用工件，逐项验证SHA及批次身份。它将逐次测量计数作为主结果，并将平台附带的概率分布保存为独立工件。平台概率值的处理机制和轴语义由后续资料复核确定。

对账仅处理原检查代码PROBABILITY_COUNTS_MISMATCH所定位的完整原始测量响应；每条均需通过ID、测量列、0/1取值、1,024次测量和shots守恒检查。逐批保留对账前账本快照、派生意图、结果SHA和完成回执。相同原始身份再次对账时核验已有工件。全部对账操作在本地文件层执行。

在冻结实现目录和对应Python环境中运行：

    python -B hardware_result_reconcile_v1.py plan --campaign CAMPAIGN --package PACKAGE
    python -B hardware_result_reconcile_v1.py apply --campaign CAMPAIGN --package PACKAGE

当前活动、进程身份、窗口截止和实际计数见[运行入口](../../../04_experiments/runs/e01_e07_remote_20260907T160709Z/hardware_recovery.md)。
