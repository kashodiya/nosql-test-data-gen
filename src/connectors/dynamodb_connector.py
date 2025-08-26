

import boto3
import pandas as pd
from typing import Dict, List, Any, Optional
from src.connectors.base import DataConnector, SchemaDiscovery
from botocore.exceptions import ClientError
from decimal import Decimal
import json


class DynamoDBConnector(DataConnector):
    """Connector for Amazon DynamoDB data sources."""
    
    def __init__(self, connection_params: Dict[str, Any]):
        super().__init__(connection_params)
        self.table_name = connection_params.get('table')
        self.region = connection_params.get('region', 'us-east-1')
        self.primary_key = connection_params.get('primary_key', 'id')
    
    def connect(self) -> None:
        """Establish connection to DynamoDB."""
        try:
            self._connection = boto3.resource(
                'dynamodb',
                region_name=self.region,
                aws_access_key_id=self.connection_params.get('access_key_id'),
                aws_secret_access_key=self.connection_params.get('secret_access_key')
            )
            
            # Test connection by describing the table
            self._table = self._connection.Table(self.table_name)
            self._table.load()
        except ClientError as e:
            raise ConnectionError(f"Failed to connect to DynamoDB: {e}")
    
    def disconnect(self) -> None:
        """Close DynamoDB connection."""
        self._connection = None
        self._table = None
    
    def get_schema(self, table_name: str = None) -> Dict[str, Any]:
        """Get schema information for the DynamoDB table."""
        if not table_name:
            table_name = self.table_name
        
        try:
            # Get table description
            table_desc = self._table.meta.client.describe_table(TableName=table_name)
            
            # Sample some data to infer schema
            sample_df = self.sample_data(table_name, sample_size=100)
            schema = SchemaDiscovery.analyze_dataframe(sample_df)
            
            # Add DynamoDB-specific information
            key_schema = table_desc['Table']['KeySchema']
            attribute_definitions = table_desc['Table']['AttributeDefinitions']
            
            # Mark key attributes
            for key_info in key_schema:
                attr_name = key_info['AttributeName']
                if attr_name in schema:
                    schema[attr_name]['is_key'] = True
                    schema[attr_name]['key_type'] = key_info['KeyType']
            
            # Add attribute type information
            for attr_def in attribute_definitions:
                attr_name = attr_def['AttributeName']
                if attr_name in schema:
                    schema[attr_name]['dynamodb_type'] = attr_def['AttributeType']
            
            return schema
        
        except ClientError as e:
            raise RuntimeError(f"Failed to get schema from DynamoDB: {e}")
    
    def sample_data(self, table_name: str = None, sample_size: int = 1000) -> pd.DataFrame:
        """Sample data from DynamoDB table using scan operation."""
        if not table_name:
            table_name = self.table_name
        
        try:
            items = []
            scan_kwargs = {
                'Limit': min(sample_size, 1000)  # DynamoDB scan limit
            }
            
            while len(items) < sample_size:
                response = self._table.scan(**scan_kwargs)
                items.extend(response.get('Items', []))
                
                # Check if there are more items to scan
                if 'LastEvaluatedKey' not in response:
                    break
                
                scan_kwargs['ExclusiveStartKey'] = response['LastEvaluatedKey']
                
                # Update limit for remaining items
                remaining = sample_size - len(items)
                scan_kwargs['Limit'] = min(remaining, 1000)
            
            # Convert to DataFrame
            if items:
                # Convert DynamoDB items to regular Python objects
                converted_items = [self._convert_dynamodb_item(item) for item in items[:sample_size]]
                return pd.DataFrame(converted_items)
            else:
                return pd.DataFrame()
        
        except ClientError as e:
            raise RuntimeError(f"Failed to sample data from DynamoDB: {e}")
    
    def query_data(self, query: Dict[str, Any]) -> pd.DataFrame:
        """Query data from DynamoDB based on criteria."""
        filters = query.get('filters', {})
        limit = query.get('limit', 10000)
        
        try:
            items = []
            
            # Check if we can use Query operation (requires partition key)
            if self.primary_key in filters:
                items = self._query_by_key(filters, limit)
            else:
                items = self._scan_with_filters(filters, limit)
            
            # Convert to DataFrame
            if items:
                converted_items = [self._convert_dynamodb_item(item) for item in items]
                return pd.DataFrame(converted_items)
            else:
                return pd.DataFrame()
        
        except ClientError as e:
            raise RuntimeError(f"Failed to query data from DynamoDB: {e}")
    
    def get_record_count(self, table_name: str = None) -> int:
        """Get approximate record count from DynamoDB table."""
        if not table_name:
            table_name = self.table_name
        
        try:
            table_desc = self._table.meta.client.describe_table(TableName=table_name)
            return table_desc['Table']['ItemCount']
        except ClientError as e:
            raise RuntimeError(f"Failed to get record count from DynamoDB: {e}")
    
    def _query_by_key(self, filters: Dict[str, Any], limit: int) -> List[Dict]:
        """Query DynamoDB using the Query operation when partition key is available."""
        key_condition = None
        filter_expression = None
        expression_attribute_values = {}
        expression_attribute_names = {}
        
        # Build key condition for partition key
        pk_filter = filters.get(self.primary_key)
        if isinstance(pk_filter, dict):
            if pk_filter.get('operator') == 'eq':
                key_condition = f"#{self.primary_key} = :pk_val"
                expression_attribute_names[f"#{self.primary_key}"] = self.primary_key
                expression_attribute_values[':pk_val'] = pk_filter['value']
        else:
            key_condition = f"#{self.primary_key} = :pk_val"
            expression_attribute_names[f"#{self.primary_key}"] = self.primary_key
            expression_attribute_values[':pk_val'] = pk_filter
        
        # Build filter expression for other attributes
        filter_conditions = []
        for field, criteria in filters.items():
            if field == self.primary_key:
                continue  # Already handled in key condition
            
            attr_name = f"#{field}"
            attr_value = f":{field}_val"
            expression_attribute_names[attr_name] = field
            
            if isinstance(criteria, dict):
                operator = criteria.get('operator', 'eq')
                value = criteria.get('value')
                values = criteria.get('values')
                
                if operator == 'eq' and value is not None:
                    filter_conditions.append(f"{attr_name} = {attr_value}")
                    expression_attribute_values[attr_value] = value
                elif operator == 'in' and values is not None:
                    in_values = [f":{field}_val_{i}" for i in range(len(values))]
                    filter_conditions.append(f"{attr_name} IN ({', '.join(in_values)})")
                    for i, val in enumerate(values):
                        expression_attribute_values[f":{field}_val_{i}"] = val
            else:
                filter_conditions.append(f"{attr_name} = {attr_value}")
                expression_attribute_values[attr_value] = criteria
        
        if filter_conditions:
            filter_expression = ' AND '.join(filter_conditions)
        
        # Execute query
        query_kwargs = {
            'KeyConditionExpression': key_condition,
            'Limit': min(limit, 1000)
        }
        
        if filter_expression:
            query_kwargs['FilterExpression'] = filter_expression
        
        if expression_attribute_names:
            query_kwargs['ExpressionAttributeNames'] = expression_attribute_names
        
        if expression_attribute_values:
            query_kwargs['ExpressionAttributeValues'] = expression_attribute_values
        
        items = []
        while len(items) < limit:
            response = self._table.query(**query_kwargs)
            items.extend(response.get('Items', []))
            
            if 'LastEvaluatedKey' not in response:
                break
            
            query_kwargs['ExclusiveStartKey'] = response['LastEvaluatedKey']
            remaining = limit - len(items)
            query_kwargs['Limit'] = min(remaining, 1000)
        
        return items[:limit]
    
    def _scan_with_filters(self, filters: Dict[str, Any], limit: int) -> List[Dict]:
        """Scan DynamoDB table with filter expressions."""
        filter_expression = None
        expression_attribute_values = {}
        expression_attribute_names = {}
        
        # Build filter expression
        filter_conditions = []
        for field, criteria in filters.items():
            attr_name = f"#{field}"
            attr_value = f":{field}_val"
            expression_attribute_names[attr_name] = field
            
            if isinstance(criteria, dict):
                operator = criteria.get('operator', 'eq')
                value = criteria.get('value')
                values = criteria.get('values')
                
                if operator == 'eq' and value is not None:
                    filter_conditions.append(f"{attr_name} = {attr_value}")
                    expression_attribute_values[attr_value] = value
                elif operator == 'in' and values is not None:
                    in_values = [f":{field}_val_{i}" for i in range(len(values))]
                    filter_conditions.append(f"{attr_name} IN ({', '.join(in_values)})")
                    for i, val in enumerate(values):
                        expression_attribute_values[f":{field}_val_{i}"] = val
            else:
                filter_conditions.append(f"{attr_name} = {attr_value}")
                expression_attribute_values[attr_value] = criteria
        
        if filter_conditions:
            filter_expression = ' AND '.join(filter_conditions)
        
        # Execute scan
        scan_kwargs = {
            'Limit': min(limit, 1000)
        }
        
        if filter_expression:
            scan_kwargs['FilterExpression'] = filter_expression
        
        if expression_attribute_names:
            scan_kwargs['ExpressionAttributeNames'] = expression_attribute_names
        
        if expression_attribute_values:
            scan_kwargs['ExpressionAttributeValues'] = expression_attribute_values
        
        items = []
        while len(items) < limit:
            response = self._table.scan(**scan_kwargs)
            items.extend(response.get('Items', []))
            
            if 'LastEvaluatedKey' not in response:
                break
            
            scan_kwargs['ExclusiveStartKey'] = response['LastEvaluatedKey']
            remaining = limit - len(items)
            scan_kwargs['Limit'] = min(remaining, 1000)
        
        return items[:limit]
    
    def _convert_dynamodb_item(self, item: Dict) -> Dict:
        """Convert DynamoDB item to regular Python objects."""
        def convert_value(value):
            if isinstance(value, Decimal):
                return float(value)
            elif isinstance(value, dict):
                return {k: convert_value(v) for k, v in value.items()}
            elif isinstance(value, list):
                return [convert_value(v) for v in value]
            else:
                return value
        
        return {k: convert_value(v) for k, v in item.items()}


