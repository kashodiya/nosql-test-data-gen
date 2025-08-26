


import pandas as pd
import numpy as np
from typing import Dict, List, Any, Optional
from src.core.models import LoadTestSpec, DataPattern
from src.entities.registry import EntityRegistry
from src.connectors.base import DataConnector
from src.connectors.s3_connector import S3Connector
from src.connectors.dynamodb_connector import DynamoDBConnector
from faker import Faker
import random
import uuid
from scipy import stats
from concurrent.futures import ThreadPoolExecutor, as_completed
import multiprocessing


class LoadTestGenerator:
    """Generator for creating large-scale load test datasets."""
    
    def __init__(self, entity_registry: EntityRegistry):
        self.entity_registry = entity_registry
        self.faker = Faker()
        self._connectors: Dict[str, DataConnector] = {}
        self._patterns_cache: Dict[str, List[DataPattern]] = {}
    
    def generate(self, spec: LoadTestSpec) -> Dict[str, pd.DataFrame]:
        """Generate load test data based on specification."""
        result = {}
        
        # Analyze patterns from source data if needed
        self._analyze_patterns(spec)
        
        # Generate data for each entity in parallel
        with ThreadPoolExecutor(max_workers=min(len(spec.entities), multiprocessing.cpu_count())) as executor:
            future_to_entity = {}
            
            for entity_name, entity_config in spec.entities.items():
                future = executor.submit(
                    self._generate_entity_load_data,
                    entity_name,
                    entity_config,
                    spec
                )
                future_to_entity[future] = entity_name
            
            for future in as_completed(future_to_entity):
                entity_name = future_to_entity[future]
                try:
                    entity_data = future.get()
                    result[entity_name] = entity_data
                except Exception as e:
                    print(f"Error generating data for entity {entity_name}: {e}")
                    result[entity_name] = pd.DataFrame()
        
        # Apply relationships if required
        if spec.relationships_maintained:
            result = self._maintain_relationships(result, spec)
        
        return result
    
    def _analyze_patterns(self, spec: LoadTestSpec) -> None:
        """Analyze patterns from source data for realistic generation."""
        for entity_name, entity_config in spec.entities.items():
            if entity_config.get('pattern_source') == 'production_sample':
                patterns = self._discover_entity_patterns(entity_name)
                self._patterns_cache[entity_name] = patterns
    
    def _discover_entity_patterns(self, entity_name: str) -> List[DataPattern]:
        """Discover data patterns from entity sources."""
        entity_def = self.entity_registry.get_entity(entity_name)
        if not entity_def:
            return []
        
        patterns = []
        
        for source in entity_def.sources:
            try:
                connector = self._get_connector(source)
                with connector:
                    # Sample data for pattern analysis
                    sample_data = connector.sample_data(
                        source.table or '', 
                        sample_size=10000
                    )
                    
                    if not sample_data.empty:
                        entity_patterns = self._analyze_dataframe_patterns(
                            sample_data, 
                            entity_name
                        )
                        patterns.extend(entity_patterns)
            
            except Exception as e:
                print(f"Warning: Failed to analyze patterns for {entity_name}: {e}")
                continue
        
        return patterns
    
    def _analyze_dataframe_patterns(self, df: pd.DataFrame, entity_name: str) -> List[DataPattern]:
        """Analyze patterns in a DataFrame."""
        patterns = []
        
        for column in df.columns:
            column_data = df[column].dropna()
            
            if column_data.empty:
                continue
            
            # Analyze numeric patterns
            if column_data.dtype in ['int64', 'float64']:
                patterns.extend(self._analyze_numeric_patterns(column_data, entity_name, column))
            
            # Analyze categorical patterns
            elif column_data.dtype == 'object':
                patterns.extend(self._analyze_categorical_patterns(column_data, entity_name, column))
            
            # Analyze temporal patterns
            if 'date' in column.lower() or 'time' in column.lower():
                patterns.extend(self._analyze_temporal_patterns(column_data, entity_name, column))
        
        return patterns
    
    def _analyze_numeric_patterns(self, data: pd.Series, entity: str, field: str) -> List[DataPattern]:
        """Analyze numeric data patterns."""
        patterns = []
        
        # Distribution analysis
        try:
            # Test for normal distribution
            _, p_value = stats.normaltest(data)
            if p_value > 0.05:  # Likely normal
                patterns.append(DataPattern(
                    entity=entity,
                    field=field,
                    pattern_type="normal_distribution",
                    pattern_data={
                        "mean": float(data.mean()),
                        "std": float(data.std()),
                        "min": float(data.min()),
                        "max": float(data.max())
                    },
                    confidence=1.0 - p_value,
                    sample_size=len(data)
                ))
            
            # Test for exponential distribution
            if (data > 0).all():
                _, p_value_exp = stats.kstest(data, 'expon')
                if p_value_exp > 0.05:
                    patterns.append(DataPattern(
                        entity=entity,
                        field=field,
                        pattern_type="exponential_distribution",
                        pattern_data={
                            "scale": float(1.0 / data.mean()),
                            "min": float(data.min()),
                            "max": float(data.max())
                        },
                        confidence=1.0 - p_value_exp,
                        sample_size=len(data)
                    ))
            
            # Range pattern
            patterns.append(DataPattern(
                entity=entity,
                field=field,
                pattern_type="range",
                pattern_data={
                    "min": float(data.min()),
                    "max": float(data.max()),
                    "median": float(data.median()),
                    "q25": float(data.quantile(0.25)),
                    "q75": float(data.quantile(0.75))
                },
                confidence=1.0,
                sample_size=len(data)
            ))
        
        except Exception as e:
            print(f"Warning: Failed to analyze numeric patterns for {field}: {e}")
        
        return patterns
    
    def _analyze_categorical_patterns(self, data: pd.Series, entity: str, field: str) -> List[DataPattern]:
        """Analyze categorical data patterns."""
        patterns = []
        
        try:
            value_counts = data.value_counts()
            total_count = len(data)
            
            # Frequency distribution
            frequency_dist = {}
            for value, count in value_counts.items():
                frequency_dist[str(value)] = count / total_count
            
            patterns.append(DataPattern(
                entity=entity,
                field=field,
                pattern_type="categorical_distribution",
                pattern_data={
                    "frequencies": frequency_dist,
                    "unique_count": len(value_counts),
                    "most_common": str(value_counts.index[0]) if len(value_counts) > 0 else None
                },
                confidence=1.0,
                sample_size=len(data)
            ))
            
            # Check for Zipf distribution (common in real-world data)
            if len(value_counts) > 10:
                ranks = np.arange(1, len(value_counts) + 1)
                frequencies = value_counts.values
                
                # Fit Zipf distribution
                try:
                    log_ranks = np.log(ranks)
                    log_freqs = np.log(frequencies)
                    slope, intercept, r_value, _, _ = stats.linregress(log_ranks, log_freqs)
                    
                    if r_value ** 2 > 0.8:  # Good fit
                        patterns.append(DataPattern(
                            entity=entity,
                            field=field,
                            pattern_type="zipf_distribution",
                            pattern_data={
                                "alpha": -slope,
                                "scale": np.exp(intercept),
                                "r_squared": r_value ** 2
                            },
                            confidence=r_value ** 2,
                            sample_size=len(data)
                        ))
                except Exception:
                    pass  # Zipf fitting failed
        
        except Exception as e:
            print(f"Warning: Failed to analyze categorical patterns for {field}: {e}")
        
        return patterns
    
    def _analyze_temporal_patterns(self, data: pd.Series, entity: str, field: str) -> List[DataPattern]:
        """Analyze temporal data patterns."""
        patterns = []
        
        try:
            # Try to convert to datetime
            datetime_data = pd.to_datetime(data, errors='coerce').dropna()
            
            if not datetime_data.empty:
                # Time range pattern
                patterns.append(DataPattern(
                    entity=entity,
                    field=field,
                    pattern_type="temporal_range",
                    pattern_data={
                        "start": datetime_data.min().isoformat(),
                        "end": datetime_data.max().isoformat(),
                        "span_days": (datetime_data.max() - datetime_data.min()).days
                    },
                    confidence=1.0,
                    sample_size=len(datetime_data)
                ))
        
        except Exception as e:
            print(f"Warning: Failed to analyze temporal patterns for {field}: {e}")
        
        return patterns
    
    def _generate_entity_load_data(
        self, 
        entity_name: str, 
        entity_config: Dict[str, Any], 
        spec: LoadTestSpec
    ) -> pd.DataFrame:
        """Generate load test data for a specific entity."""
        
        entity_def = self.entity_registry.get_entity(entity_name)
        if not entity_def:
            raise ValueError(f"Entity '{entity_name}' not found in registry")
        
        count = entity_config.get('count', spec.volume // len(spec.entities))
        distribution = entity_config.get('distribution', spec.distribution)
        
        # Get patterns for this entity
        patterns = self._patterns_cache.get(entity_name, [])
        
        # Generate data based on patterns or schema
        if patterns:
            return self._generate_from_patterns(entity_name, count, patterns, spec.data_variance)
        else:
            return self._generate_synthetic_load_data(entity_def, count, distribution)
    
    def _generate_from_patterns(
        self, 
        entity_name: str, 
        count: int, 
        patterns: List[DataPattern],
        variance: float
    ) -> pd.DataFrame:
        """Generate data based on discovered patterns."""
        
        data = {}
        field_patterns = {}
        
        # Group patterns by field
        for pattern in patterns:
            if pattern.field not in field_patterns:
                field_patterns[pattern.field] = []
            field_patterns[pattern.field].append(pattern)
        
        # Generate data for each field
        for field, field_pattern_list in field_patterns.items():
            # Use the pattern with highest confidence
            best_pattern = max(field_pattern_list, key=lambda p: p.confidence)
            data[field] = self._generate_field_data(best_pattern, count, variance)
        
        # Add any missing essential fields
        if 'id' not in data:
            data['id'] = [str(uuid.uuid4()) for _ in range(count)]
        
        return pd.DataFrame(data)
    
    def _generate_field_data(self, pattern: DataPattern, count: int, variance: float) -> List[Any]:
        """Generate data for a field based on its pattern."""
        
        if pattern.pattern_type == "normal_distribution":
            mean = pattern.pattern_data["mean"]
            std = pattern.pattern_data["std"] * (1 + variance)
            min_val = pattern.pattern_data["min"]
            max_val = pattern.pattern_data["max"]
            
            values = np.random.normal(mean, std, count)
            values = np.clip(values, min_val, max_val)
            
            return values.tolist()
        
        elif pattern.pattern_type == "exponential_distribution":
            scale = pattern.pattern_data["scale"]
            min_val = pattern.pattern_data["min"]
            max_val = pattern.pattern_data["max"]
            
            values = np.random.exponential(1/scale, count)
            values = np.clip(values, min_val, max_val)
            
            return values.tolist()
        
        elif pattern.pattern_type == "categorical_distribution":
            frequencies = pattern.pattern_data["frequencies"]
            categories = list(frequencies.keys())
            weights = list(frequencies.values())
            
            # Add some variance to weights
            if variance > 0:
                weights = [w * (1 + random.uniform(-variance, variance)) for w in weights]
                weights = [max(0, w) for w in weights]  # Ensure non-negative
            
            return random.choices(categories, weights=weights, k=count)
        
        elif pattern.pattern_type == "zipf_distribution":
            alpha = pattern.pattern_data["alpha"]
            unique_count = min(1000, count)  # Limit unique values
            
            # Generate Zipf-distributed values
            values = np.random.zipf(alpha, count)
            values = values % unique_count  # Wrap to available range
            
            return [f"value_{v}" for v in values]
        
        elif pattern.pattern_type == "range":
            min_val = pattern.pattern_data["min"]
            max_val = pattern.pattern_data["max"]
            
            return [random.uniform(min_val, max_val) for _ in range(count)]
        
        elif pattern.pattern_type == "temporal_range":
            start_date = pd.to_datetime(pattern.pattern_data["start"])
            end_date = pd.to_datetime(pattern.pattern_data["end"])
            
            # Generate random dates in range
            time_range = (end_date - start_date).total_seconds()
            random_seconds = [random.uniform(0, time_range) for _ in range(count)]
            dates = [start_date + pd.Timedelta(seconds=s) for s in random_seconds]
            
            return [d.isoformat() for d in dates]
        
        else:
            # Default: generate random strings
            return [self.faker.word() for _ in range(count)]
    
    def _generate_synthetic_load_data(
        self, 
        entity_def, 
        count: int, 
        distribution: str
    ) -> pd.DataFrame:
        """Generate synthetic load data when no patterns are available."""
        
        data = {}
        
        if entity_def.entity_schema:
            for field_name, field_info in entity_def.entity_schema.items():
                data[field_name] = self._generate_synthetic_field(
                    field_name, 
                    field_info, 
                    count, 
                    distribution
                )
        else:
            # Default schema for load testing
            data = {
                'id': [str(uuid.uuid4()) for _ in range(count)],
                'name': [self.faker.name() for _ in range(count)],
                'value': self._generate_numeric_load_data(count, distribution),
                'category': [self.faker.word() for _ in range(count)],
                'created_at': [self.faker.date_time().isoformat() for _ in range(count)]
            }
        
        return pd.DataFrame(data)
    
    def _generate_synthetic_field(
        self, 
        field_name: str, 
        field_info: Dict[str, Any], 
        count: int, 
        distribution: str
    ) -> List[Any]:
        """Generate synthetic data for a specific field."""
        
        if field_name.lower().endswith('_id') or field_name.lower() == 'id':
            return [str(uuid.uuid4()) for _ in range(count)]
        
        elif 'email' in field_name.lower():
            return [self.faker.email() for _ in range(count)]
        
        elif 'name' in field_name.lower():
            return [self.faker.name() for _ in range(count)]
        
        elif field_info.get('type') in ['int64', 'float64']:
            return self._generate_numeric_load_data(count, distribution)
        
        else:
            return [self.faker.word() for _ in range(count)]
    
    def _generate_numeric_load_data(self, count: int, distribution: str) -> List[float]:
        """Generate numeric data based on specified distribution."""
        
        if distribution == 'normal':
            return np.random.normal(100, 20, count).tolist()
        
        elif distribution == 'exponential':
            return np.random.exponential(50, count).tolist()
        
        elif distribution == 'uniform':
            return np.random.uniform(0, 200, count).tolist()
        
        elif distribution == 'zipf':
            # Generate Zipf distribution
            values = np.random.zipf(1.5, count)
            return (values * 10).tolist()  # Scale up
        
        else:
            # Default to normal
            return np.random.normal(100, 20, count).tolist()
    
    def _maintain_relationships(
        self, 
        entity_data: Dict[str, pd.DataFrame], 
        spec: LoadTestSpec
    ) -> Dict[str, pd.DataFrame]:
        """Maintain referential integrity between entities."""
        
        # Process entities in dependency order
        processing_order = self._determine_processing_order(entity_data.keys())
        
        for entity_name in processing_order:
            if entity_name not in entity_data:
                continue
            
            entity_def = self.entity_registry.get_entity(entity_name)
            if not entity_def:
                continue
            
            df = entity_data[entity_name]
            
            for relationship in entity_def.relationships:
                related_entity = relationship.entity
                foreign_key = relationship.foreign_key
                
                if related_entity in entity_data and relationship.type.value == 'many_to_one':
                    # Update foreign keys to reference existing related records
                    related_df = entity_data[related_entity]
                    if not related_df.empty:
                        related_ids = related_df.iloc[:, 0].tolist()  # Assume first column is ID
                        df[foreign_key] = np.random.choice(related_ids, size=len(df))
            
            entity_data[entity_name] = df
        
        return entity_data
    
    def _determine_processing_order(self, entity_names) -> List[str]:
        """Determine processing order based on dependencies."""
        # Simplified version - in practice, would use topological sort
        return list(entity_names)
    
    def _get_connector(self, source) -> DataConnector:
        """Get or create a connector for the data source."""
        source_key = f"{source.type}_{source.table or source.bucket}"
        
        if source_key not in self._connectors:
            if source.type.value == 's3':
                self._connectors[source_key] = S3Connector(source.connection_params)
            elif source.type.value == 'dynamodb':
                connection_params = source.connection_params.copy()
                connection_params['table'] = source.table
                connection_params['primary_key'] = source.primary_key
                self._connectors[source_key] = DynamoDBConnector(connection_params)
            else:
                raise ValueError(f"Unsupported source type: {source.type}")
        
        return self._connectors[source_key]



