
from abc import ABC, abstractmethod
from typing import Dict, List, Any, Optional, Iterator
import pandas as pd


class DataConnector(ABC):
    """Abstract base class for data source connectors."""
    
    def __init__(self, connection_params: Dict[str, Any]):
        self.connection_params = connection_params
        self._connection = None
    
    @abstractmethod
    def connect(self) -> None:
        """Establish connection to the data source."""
        pass
    
    @abstractmethod
    def disconnect(self) -> None:
        """Close connection to the data source."""
        pass
    
    @abstractmethod
    def get_schema(self, table_name: str) -> Dict[str, Any]:
        """Get schema information for a table/collection."""
        pass
    
    @abstractmethod
    def sample_data(self, table_name: str, sample_size: int = 1000) -> pd.DataFrame:
        """Sample data from the source for pattern analysis."""
        pass
    
    @abstractmethod
    def query_data(self, query: Dict[str, Any]) -> pd.DataFrame:
        """Query data based on criteria."""
        pass
    
    @abstractmethod
    def get_record_count(self, table_name: str) -> int:
        """Get total record count for a table."""
        pass
    
    def __enter__(self):
        self.connect()
        return self
    
    def __exit__(self, exc_type, exc_val, exc_tb):
        self.disconnect()


class SchemaDiscovery:
    """Utility class for discovering data schemas and patterns."""
    
    @staticmethod
    def analyze_dataframe(df: pd.DataFrame) -> Dict[str, Any]:
        """Analyze a DataFrame to discover schema and patterns."""
        schema = {}
        
        for column in df.columns:
            column_info = {
                'type': str(df[column].dtype),
                'nullable': df[column].isnull().any(),
                'unique_count': df[column].nunique(),
                'sample_values': df[column].dropna().head(10).tolist()
            }
            
            # Detect potential patterns
            if df[column].dtype == 'object':
                # String patterns
                column_info['max_length'] = df[column].str.len().max() if not df[column].empty else 0
                column_info['min_length'] = df[column].str.len().min() if not df[column].empty else 0
                
                # Check for common patterns
                if column.lower().endswith('_id') or column.lower() == 'id':
                    column_info['likely_identifier'] = True
                
                if '@' in str(df[column].iloc[0]) if not df[column].empty else False:
                    column_info['likely_email'] = True
            
            elif df[column].dtype in ['int64', 'float64']:
                # Numeric patterns
                column_info['min_value'] = df[column].min()
                column_info['max_value'] = df[column].max()
                column_info['mean'] = df[column].mean()
                column_info['std'] = df[column].std()
            
            schema[column] = column_info
        
        return schema

