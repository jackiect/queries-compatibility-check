from enum import Enum


class Task(Enum):
    CREATED = 'Created'
    STOPPED = 'Stopped'
    FINISHED = 'Finished'
    IN_PROGRESS = 'In-progress'
    ERROR = 'Error'


class QueryLog(Enum):
    CREATED = 'Created'
    FAILED = 'Failed'
    CHECKED_SAMPLE = 'CheckedSample'
    CHECKED = 'Checked'


# MYSQL COMMAND NUM
COM_INIT_DB = '2'        # 切换 数据库
COM_QUERY = '3'          # 执行普通 SQL 文本语句
COM_STMT_PREPARE = '22'  # 预处理 SQL
COM_STMT_EXECUTE = '23'  # 执行已预处理的语句
