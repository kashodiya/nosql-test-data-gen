



import pandas as pd
import json
import csv
from typing import Dict, Any, List
from pathlib import Path
import zipfile
import io


class DataExporter:
    """Utility class for exporting generated test data in various formats."""
    
    @staticmethod
    def export_to_json(data: Dict[str, pd.DataFrame], output_path: str) -> str:
        """Export data to JSON format."""
        json_data = {}
        
        for entity_name, df in data.items():
            json_data[entity_name] = df.to_dict('records')
        
        with open(output_path, 'w') as f:
            json.dump(json_data, f, indent=2, default=str)
        
        return output_path
    
    @staticmethod
    def export_to_csv(data: Dict[str, pd.DataFrame], output_dir: str) -> List[str]:
        """Export data to separate CSV files for each entity."""
        output_files = []
        output_path = Path(output_dir)
        output_path.mkdir(parents=True, exist_ok=True)
        
        for entity_name, df in data.items():
            csv_file = output_path / f"{entity_name}.csv"
            df.to_csv(csv_file, index=False)
            output_files.append(str(csv_file))
        
        return output_files
    
    @staticmethod
    def export_to_parquet(data: Dict[str, pd.DataFrame], output_dir: str) -> List[str]:
        """Export data to Parquet format for efficient storage."""
        output_files = []
        output_path = Path(output_dir)
        output_path.mkdir(parents=True, exist_ok=True)
        
        for entity_name, df in data.items():
            parquet_file = output_path / f"{entity_name}.parquet"
            df.to_parquet(parquet_file, index=False)
            output_files.append(str(parquet_file))
        
        return output_files
    
    @staticmethod
    def export_to_zip(data: Dict[str, pd.DataFrame], output_path: str, format: str = 'csv') -> str:
        """Export data to a ZIP archive containing multiple files."""
        
        with zipfile.ZipFile(output_path, 'w', zipfile.ZIP_DEFLATED) as zipf:
            for entity_name, df in data.items():
                if format.lower() == 'csv':
                    # Create CSV in memory
                    csv_buffer = io.StringIO()
                    df.to_csv(csv_buffer, index=False)
                    zipf.writestr(f"{entity_name}.csv", csv_buffer.getvalue())
                
                elif format.lower() == 'json':
                    # Create JSON in memory
                    json_data = df.to_dict('records')
                    json_str = json.dumps(json_data, indent=2, default=str)
                    zipf.writestr(f"{entity_name}.json", json_str)
                
                elif format.lower() == 'parquet':
                    # Create Parquet in memory
                    parquet_buffer = io.BytesIO()
                    df.to_parquet(parquet_buffer, index=False)
                    zipf.writestr(f"{entity_name}.parquet", parquet_buffer.getvalue())
        
        return output_path
    
    @staticmethod
    def export_summary_report(data: Dict[str, pd.DataFrame], output_path: str) -> str:
        """Export a summary report of the generated data."""
        
        summary = {
            "generation_summary": {
                "total_entities": len(data),
                "total_records": sum(len(df) for df in data.values()),
                "entities": {}
            }
        }
        
        for entity_name, df in data.items():
            entity_summary = {
                "record_count": len(df),
                "columns": list(df.columns),
                "column_types": {col: str(df[col].dtype) for col in df.columns},
                "sample_data": df.head(5).to_dict('records') if not df.empty else []
            }
            
            # Add basic statistics for numeric columns
            numeric_cols = df.select_dtypes(include=['number']).columns
            if len(numeric_cols) > 0:
                entity_summary["numeric_statistics"] = {}
                for col in numeric_cols:
                    entity_summary["numeric_statistics"][col] = {
                        "mean": float(df[col].mean()),
                        "min": float(df[col].min()),
                        "max": float(df[col].max()),
                        "std": float(df[col].std())
                    }
            
            summary["generation_summary"]["entities"][entity_name] = entity_summary
        
        with open(output_path, 'w') as f:
            json.dump(summary, f, indent=2, default=str)
        
        return output_path



