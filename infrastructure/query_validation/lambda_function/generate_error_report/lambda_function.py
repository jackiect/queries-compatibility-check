import boto3
import os
import csv
from enum import Enum


class Task(Enum):
    CREATED = 'Created'
    STOPPED = 'Stopped'
    FINISHED = 'Finished'
    IN_PROGRESS = 'In-progress'
    ERROR = 'Error'


s3 = boto3.client('s3')
dynamodb = boto3.resource('dynamodb')
log_table = dynamodb.Table(os.environ['LOG_TABLE_NAME'])
task_table = dynamodb.Table(os.environ['TASK_TABLE_NAME'])
bucket_name = os.environ['BUCKET_NAME']
log_status_index_name = os.environ['LOG_STATUS_INDEX_NAME']


def update_task_db(task_id, report_s3_key):
    task_table.update_item(
        Key={'task_id': task_id},
        UpdateExpression="set report_s3_key = :r, report_s3_bucket = :b",
        ExpressionAttributeValues={
            ':r': report_s3_key,
            ':b': bucket_name
        }
    )


def get_reporting_items(task_id):
    # csv_items = []

    # 返回字段
    report_projection = '#query, message, query_hash, task_id, #time, src, src_port'
    headers = report_projection.split(', ')
    attr_names = {'#query': 'query', '#time': 'time'}

    def g():
        # 失败 + 成功但需采样：走 (task_id, status) GSI 直接命中，避免全分区 FilterExpression 扫描
        for status in ('Failed', 'CheckedSample'):
            key_cond = (boto3.dynamodb.conditions.Key('task_id').eq(task_id)
                        & boto3.dynamodb.conditions.Key('status').eq(status))
            start_key = None
            while True:
                kwargs = dict(
                    IndexName=log_status_index_name,
                    KeyConditionExpression=key_cond,
                    ProjectionExpression=report_projection,
                    ExpressionAttributeNames=attr_names,
                )
                if start_key:
                    kwargs['ExclusiveStartKey'] = start_key

                response = log_table.query(**kwargs)
                for item in response['Items']:
                    _csv_item = [item['query'].replace("\"", ""), item['message'].replace("\"", ""),
                                 item['query_hash'], task_id, item['time'], item['src'], item['src_port']]
                    yield _csv_item

                start_key = response.get('LastEvaluatedKey')
                if not start_key:
                    break

    csv_items = g()
    return headers, csv_items


def lambda_handler(event, context):
    
    record = event['Records'][0]

    task_item = record['dynamodb']['NewImage']

    print(task_item)

    if 'report_s3_key' in task_item and 'report_s3_bucket' in task_item:
        return

    task_id = task_item['task_id']['S']
    status = task_item['status']['S']

    # Only process STOPPED or FINISHED event
    if status == Task.STOPPED.value or status == Task.FINISHED.value:
        headers, iter_reporting_items = get_reporting_items(task_id=task_id)

        reporting_items_key = 'failed_and_sample_reports/id={}/failed_and_sample_queries.csv'.format(task_id)
        
        # write item to csv file
        with open('/tmp/failed_and_sample_queries.csv', 'w', newline='') as csvfile:
            writer = csv.writer(csvfile, delimiter=',', quotechar='"', quoting=csv.QUOTE_MINIMAL)
            writer.writerow(headers)
            writer.writerows(iter_reporting_items)

        s3.upload_file('/tmp/failed_and_sample_queries.csv', bucket_name, reporting_items_key)

        update_task_db(task_id=task_id, report_s3_key=reporting_items_key)