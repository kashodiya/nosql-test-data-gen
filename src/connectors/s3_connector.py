

import boto3
import pandas as pd
from typing import Dict, List, Any, Optional
from src.connectors.base import DataConnector, SchemaDiscovery
import json
import io
from botocore.exceptions import ClientError


class S3Connector(DataConnector):
    """Connector for Amazon S3 data sources."""
    
    def __init__(self, connection_params: Dict[str, Any]):
        super().__init__(connection_params)
        self.bucket_name = connection_params.get('bucket')
        self.prefix = connection_params.get('prefix', '')
        self.format = connection_params.get('format', 'json')
        self.region = connection_params.get('region', 'us-east-1')
    
    def connect(self) -> None:
        """Establish connection to S3."""
        try:
            self._connection = boto3.client(
                's3',
                region_name=self.region,
                aws_access_key_id=self.connection_params.get('access_key_id'),
                aws_secret_access_key=self.connection_params.get('secret_access_key')
            )
            # Test connection
            self._connection.head_bucket(Bucket=self.bucket_name)
        except ClientError as e:
            raise ConnectionError(f"Failed to connect to S3: {e}")
    
    def disconnect(self) -> None:
        """Close S3 connection."""
        self._connection = None
    
    def get_schema(self, table_name: str) -> Dict[str, Any]:
        """Get schema by sampling files in the specified prefix."""
        sample_df = self.sample_data(table_name, sample_size=100)
        return SchemaDiscovery.analyze_dataframe(sample_df)
    
    def sample_data(self, table_name: str, sample_size: int = 1000) -> pd.DataFrame:
        """Sample data from S3 files."""
        prefix = f"{self.prefix}/{table_name}" if table_name else self.prefix
        
        try:
            # List objects in the prefix
            response = self._connection.list_objects_v2(
                Bucket=self.bucket_name,
                Prefix=prefix,
                MaxKeys=10  # Limit to first 10 files for sampling
            )
            
            if 'Contents' not in response:
                return pd.DataFrame()
            
            all_data = []
            records_collected = 0
            
            for obj in response['Contents']:
                if records_collected >= sample_size:
                    break
                
                # Read file content
                file_content = self._connection.get_object(
                    Bucket=self.bucket_name,
                    Key=obj['Key']
                )['Body'].read()
                
                # Parse based on format
                df = self._parse_file_content(file_content, obj['Key'])
                
                if not df.empty:
                    remaining_needed = sample_size - records_collected
                    if len(df) > remaining_needed:
                        df = df.head(remaining_needed)
                    
                    all_data.append(df)
                    records_collected += len(df)
            
            return pd.concat(all_data, ignore_index=True) if all_data else pd.DataFrame()
        
        except ClientError as e:
            raise RuntimeError(f"Failed to sample data from S3: {e}")
    
    def query_data(self, query: Dict[str, Any]) -> pd.DataFrame:
        """Query data from S3 files based on criteria."""
        table_name = query.get('table_name', '')
        filters = query.get('filters', {})
        limit = query.get('limit', 10000)
        
        prefix = f"{self.prefix}/{table_name}" if table_name else self.prefix
        
        try:
            # List all objects in the prefix
            paginator = self._connection.get_paginator('list_objects_v2')
            page_iterator = paginator.paginate(Bucket=self.bucket_name, Prefix=prefix)
            
            all_data = []
            records_collected = 0
            
            for page in page_iterator:
                if 'Contents' not in page:
                    continue
                
                for obj in page['Contents']:
                    if records_collected >= limit:
                        break
                    
                    # Read and parse file
                    file_content = self._connection.get_object(
                        Bucket=self.bucket_name,
                        Key=obj['Key']
                    )['Body'].read()
                    
                    df = self._parse_file_content(file_content, obj['Key'])
                    
                    if not df.empty:
                        # Apply filters
                        filtered_df = self._apply_filters(df, filters)
                        
                        if not filtered_df.empty:
                            remaining_needed = limit - records_collected
                            if len(filtered_df) > remaining_needed:
                                filtered_df = filtered_df.head(remaining_needed)
                            
                            all_data.append(filtered_df)
                            records_collected += len(filtered_df)
                
                if records_collected >= limit:
                    break
            
            return pd.concat(all_data, ignore_index=True) if all_data else pd.DataFrame()
        
        except ClientError as e:
            raise RuntimeError(f"Failed to query data from S3: {e}")
    
    def get_record_count(self, table_name: str) -> int:
        """Get approximate record count by sampling files."""
        prefix = f"{self.prefix}/{table_name}" if table_name else self.prefix
        
        try:
            # Sample a few files to estimate average records per file
            response = self._connection.list_objects_v2(
                Bucket=self.bucket_name,
                Prefix=prefix,
                MaxKeys=5
            )
            
            if 'Contents' not in response:
                return 0
            
            total_files = self._get_total_file_count(prefix)
            sample_records = 0
            sample_files = 0
            
            for obj in response['Contents']:
                file_content = self._connection.get_object(
                    Bucket=self.bucket_name,
                    Key=obj['Key']
                )['Body'].read()
                
                df = self._parse_file_content(file_content, obj['Key'])
                sample_records += len(df)
                sample_files += 1
            
            if sample_files == 0:
                return 0
            
            avg_records_per_file = sample_records / sample_files
            return int(avg_records_per_file * total_files)
        
        except ClientError as e:
            raise RuntimeError(f"Failed to get record count from S3: {e}")
    
    def _parse_file_content(self, content: bytes, file_key: str) -> pd.DataFrame:
        """Parse file content based on format."""
        try:
            if self.format.lower() == 'json':
                # Handle both single JSON objects and JSONL
                content_str = content.decode('utf-8')
                try:
                    # Try parsing as single JSON object
                    data = json.loads(content_str)
                    if isinstance(data, list):
                        return pd.DataFrame(data)
                    else:
                        return pd.DataFrame([data])
                except json.JSONDecodeError:
                    # Try parsing as JSONL
                    lines = content_str.strip().split('\n')
                    data = [json.loads(line) for line in lines if line.strip()]
                    return pd.DataFrame(data)
            
            elif self.format.lower() == 'csv':
                return pd.read_csv(io.StringIO(content.decode('utf-8')))
            
            elif self.format.lower() == 'parquet':
                return pd.read_parquet(io.BytesIO(content))
            
            else:
                raise ValueError(f"Unsupported format: {self.format}")
        
        except Exception as e:
            print(f"Warning: Failed to parse file {file_key}: {e}")
            return pd.DataFrame()
    
    def _apply_filters(self, df: pd.DataFrame, filters: Dict[str, Any]) -> pd.DataFrame:
        """Apply filtering criteria to DataFrame."""
        filtered_df = df.copy()
        
        for field, criteria in filters.items():
            if field not in df.columns:
                continue
            
            if isinstance(criteria, dict):
                operator = criteria.get('operator', 'eq')
                value = criteria.get('value')
                values = criteria.get('values')
                range_val = criteria.get('range')
                
                if operator == 'eq' and value is not None:
                    filtered_df = filtered_df[filtered_df[field] == value]
                elif operator == 'in' and values is not None:
                    filtered_df = filtered_df[filtered_df[field].isin(values)]
                elif operator == 'range' and range_val is not None:
                    # Parse range string like "10 to 500"
                    if ' to ' in str(range_val):
                        min_val, max_val = str(range_val).split(' to ')
                        try:
                            min_val = float(min_val.strip('$'))
                            max_val = float(max_val.strip('$'))
                            filtered_df = filtered_df[
                                (filtered_df[field] >= min_val) & 
                                (filtered_df[field] <= max_val)
                            ]
                        except ValueError:
                            pass  # Skip if can't parse range
            else:
                # Simple equality filter
                filtered_df = filtered_df[filtered_df[field] == criteria]
        
        return filtered_df
    
    def _get_total_file_count(self, prefix: str) -> int:
        """Get total number of files in the prefix."""
        try:
            paginator = self._connection.get_paginator('list_objects_v2')
            page_iterator = paginator.paginate(Bucket=self.bucket_name, Prefix=prefix)
            
            count = 0
            for page in page_iterator:
                if 'Contents' in page:
                    count += len(page['Contents'])
            
            return count
        except ClientError:
            return 0


