import subprocess
import boto3
import json
import re
import logging
import logging.config
import logging.handlers

def setup_loggers():
    """配置全局logger实例"""
    # SELECT查询logger - 按小时轮转
    select_logger = logging.getLogger('select_output')
    select_logger.handlers.clear()
    select_logger.setLevel(logging.INFO)
    select_handler = logging.handlers.TimedRotatingFileHandler(
        '/home/ec2-user/agent/select_output.log',
        when='H',
        interval=1,
        backupCount=24  # 保留24小时（一天）的日志
    )
    select_handler.setFormatter(logging.Formatter('%(message)s;'))
    select_logger.addHandler(select_handler)
    select_logger.propagate = False

    # 其他查询logger - 按小时轮转
    other_logger = logging.getLogger('other_output')
    other_logger.setLevel(logging.INFO)
    other_logger.handlers.clear()
    other_handler = logging.handlers.TimedRotatingFileHandler(
        '/home/ec2-user/agent/other_output.log',
        when='H',
        interval=1,
        backupCount=24  # 保留24小时（一天）的日志
    )
    other_handler.setFormatter(logging.Formatter('%(message)s;'))
    other_logger.addHandler(other_handler)
    other_logger.propagate = False

# 初始化全局loggers
setup_loggers()

import configparser
from hashlib import blake2b
from boto3.dynamodb.conditions import Key, Attr
from multiprocessing import Pool
import sys
import traceback
from datetime import datetime

IP_EC2_MAP = {
    "10.x.y.zz": "xx-ui-sand",
    # ... ,
}

# MYSQL COMMAND NUM
COM_INIT_DB = '2'        # 切换 数据库
COM_QUERY = '3'          # 执行普通 SQL 文本语句
COM_STMT_PREPARE = '22'  # 预处理 SQL
COM_STMT_EXECUTE = '23'  # 执行已预处理的语句

command = [
                'sudo',
                'tshark',
                '-i',
                'capture0',
                '-T',
                'fields',
                '-E',
                'escape=y',
                '-e',
                'frame.time_epoch',
                '-e',
                'ip.src',
                '-e',
                'tcp.srcport',
                '-e',
                'mysql.command',
                '-e',
                'mysql.query',
                '-e',
                'mysql.field.type',
                '-Y',
                '(mysql.command=={} or mysql.command=={}) and mysql and tcp.srcport!=3306'.format(COM_QUERY, COM_STMT_PREPARE),
                # '(mysql.command==3 or mysql.command==22 or mysql.command==23) and mysql and tcp.srcport!=3306',
                '-l'
            ]


def read_config(path):
    """
    Initialize the global configuration file.
    @param path Configuration file address
    @return Configuration file DICT object"
    """
    logger = logging.getLogger(__name__)
    config = configparser.ConfigParser()
    config.read(path)
    logger.debug("Configuration is parsed: %s", {section: dict(
        config[section]) for section in config.sections()})
    return config


# Global variables
config = read_config('/home/ec2-user/agent/config.conf')

region = config.get('DEFAULT', 'region')
queue_url = config.get('DEFAULT', 'queue_url')
table_name = config.get('DEFAULT', 'task_dynamodb_name')
bucket_name = config.get('DEFAULT', 'bucket_name', fallback='')

sessions = {}
sqs_client = boto3.client('sqs', region_name=region)
sqs_url = queue_url
task_id = ''

# get current task id
dynamodb = boto3.resource('dynamodb', region_name=region)
table = dynamodb.Table(table_name)

partition_key_value = 1

response = table.query(
    KeyConditionExpression=Key('in_progress').eq(1),
    IndexName='in-progress-time-index'
)

if 'Items' in response:
    if len(response['Items']) > 0:
        task_id = response['Items'][0]['task_id']
        print('Task ID: {}'.format(task_id))
    else:
        print('No task found')
        sys.exit(0)
else:
    print('No task found')
    sys.exit(0)

pattern = r"'[^']*'"


def start_query_prepare_session(event):
    key = '{}:{}'.format(event['src'], event['src_port'])
    query = event['query']
    sessions[key] = query

    
def replace_query_parameters(query, parameters):
    full_stmt = query.replace('?', '%s') % tuple(parameters)
    # remove the new line in the full_stmt
    return full_stmt


def end_session(event):
    key = '{}:{}'.format(event['src'], event['src_port'])
    if key in sessions:
        # go through data type
        print(event['params'])
        print(type(event['params']))
        
        params_types = event['params'].split(",")

        params = []

        for params_type in params_types:
            if params_type == '8':
                params.append(1)
            else:
                params.append("''")

        event['query'] = replace_query_parameters(sessions[key], params)
        del sessions[key]
        send_command_to_queue(event)


def replace_all_placeholder_as_empty_string_value(event):
    event['query'] = event['query'].replace('?', "''")
    send_command_to_queue(event)


"""Decode escaped text fields emitted by tshark -T fields."""
_HEX_DIGITS = frozenset("0123456789abcdefABCDEF")
_SIMPLE_ESCAPES = {
    "a": "\a",
    "b": "\b",
    "f": "\f",
    "n": "\n",
    "r": "\r",
    "t": "\t",
    "v": "\v",
    "\\": "\\",
}
def decode_tshark_field(value: str) -> str:
    """Decode one tshark escaped field in a single left-to-right pass.

    Unknown and incomplete escape sequences are preserved. A doubled
    backslash is decoded once, so a SQL literal containing ``\\n`` remains a
    literal backslash followed by ``n`` rather than becoming a newline.
    """
    decoded = []
    index = 0

    while index < len(value):
        if value[index] != "\\" or index + 1 == len(value):
            decoded.append(value[index])
            index += 1
            continue

        escape = value[index + 1]
        replacement = _SIMPLE_ESCAPES.get(escape)
        if replacement is not None:
            decoded.append(replacement)
            index += 2
            continue

        if escape == "x" and index + 3 < len(value):
            digits = value[index + 2:index + 4]
            if all(digit in _HEX_DIGITS for digit in digits):
                decoded.append(chr(int(digits, 16)))
                index += 4
                continue

        if escape in "01234567":
            end = index + 2
            while end < len(value) and end < index + 4 and value[end] in "01234567":
                end += 1
            decoded.append(chr(int(value[index + 1:end], 8)))
            index = end
            continue

        decoded.append("\\")
        index += 1

    return "".join(decoded)


def send_command_to_queue(event):
    # remove comments
    # event['query'] = remove_sql_comments(event['query'])
    # remove all digits
    # event['query'] = replace_numbers_with_one(event['query'])
    # replit multiple queries （不存在多段SQL的场景）
    # queries = event['query'].split(';')

    if event['query'].strip() == '':
        return

    event['query_hash'] = blake2b(event['query'].encode()).hexdigest()
    sqs_client.send_message(
        QueueUrl=sqs_url,
        MessageBody=json.dumps(event),
    )

def process_output(output_string_tuple):
    output_string_array = output_string_tuple
    query = decode_tshark_field(output_string_array[4])

    result = {
                'task_id': task_id,
                'time': output_string_array[0],
                'src': output_string_array[1],
                'src_port': output_string_array[2],
                'command': output_string_array[3],
                'query': query,
                'params': '',
            }

    if result['src'] in IP_EC2_MAP:
        result['src'] = '{}_{}'.format(IP_EC2_MAP[result['src']], result['src'])

    if result['command'] == COM_QUERY:
        # result['query'] = re.sub(pattern, "''", output_string_array[4])
        send_command_to_queue(result)

    if result['command'] == COM_STMT_PREPARE:
        # result['query'] = re.sub(pattern, "''", output_string_array[4])
        replace_all_placeholder_as_empty_string_value(result)


def run_command():
    process = subprocess.Popen(command, stdout=subprocess.PIPE, bufsize=0)
    pool = Pool(processes=7)

    while True:
        try:
            output = process.stdout.readline()
            if output in ('', b'') and process.poll() is not None:
                break
            if output:
                _output = output.strip().decode('utf-8')
                output_string_tuple = tuple(_output.split('\t'))
                sql_cmd = output_string_tuple[3]
                # 使用全局配置的logger实例
                if sql_cmd == COM_QUERY:
                    logging.getLogger('select_output').info(_output)
                else:
                    logging.getLogger('other_output').info(_output)
                pool.apply_async(process_output, (output_string_tuple,))

        except Exception as e:
            print(e)
            error_traceback = traceback.format_exc()
            print(error_traceback)
            break

    pool.close()
    pool.join()

    try:
        import socket
        host_name = socket.gethostname().split('.')[0]
        bucket_name = bucket_name or 'db-check-bucket-<account>-<region>-<env>'
        today = datetime.now().strftime("%Y%m%d")

        logging.shutdown()

        s3 = boto3.client('s3')
        for log_file in ['select_output.log', 'other_output.log']:
            s3.upload_file(
                f'/home/ec2-user/agent/{log_file}', bucket_name,
                f'log/{today}-task_{task_id}/{host_name}_{log_file}'
            )

        run_log_key = 'log/{}-task_{}/{}_run.log'.format(today, task_id, host_name)
        s3.upload_file('/home/ec2-user/agent/run.log', bucket_name, run_log_key)
        # TODO: 上传 select_output.log 和 other_output.log 到 s3
    except Exception:
        print("failed to upload agent log to S3")
        logging.exception("failed to upload agent log to S3")


if __name__ == '__main__':
    run_command()

