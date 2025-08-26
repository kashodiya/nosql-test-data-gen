

import pandas as pd
from typing import Dict, List, Any, Optional, Set
from src.core.models import FunctionalTestSpec, EntityRequirement, GenerationCriteria
from src.entities.registry import EntityRegistry
from src.connectors.base import DataConnector
from src.connectors.s3_connector import S3Connector
from src.connectors.dynamodb_connector import DynamoDBConnector
from faker import Faker
import random
import uuid


class FunctionalTestGenerator:
    """Generator for creating functional test datasets."""
    
    def __init__(self, entity_registry: EntityRegistry):
        self.entity_registry = entity_registry
        self.faker = Faker()
        self._connectors: Dict[str, DataConnector] = {}
    
    def generate(self, spec: FunctionalTestSpec) -> Dict[str, pd.DataFrame]:
        """Generate functional test data based on specification."""
        result = {}
        entity_data_cache = {}
        
        # Process entities in dependency order
        processing_order = self._determine_processing_order(spec.entities.keys())
        
        for entity_name in processing_order:
            if entity_name not in spec.entities:
                continue
            
            requirement = spec.entities[entity_name]
            entity_def = self.entity_registry.get_entity(entity_name)
            
            if not entity_def:
                raise ValueError(f"Entity '{entity_name}' not found in registry")
            
            # Generate data for this entity
            entity_data = self._generate_entity_data(
                entity_def, 
                requirement, 
                entity_data_cache,
                spec.anonymize
            )
            
            result[entity_name] = entity_data
            entity_data_cache[entity_name] = entity_data
        
        return result
    
    def _determine_processing_order(self, entity_names: Set[str]) -> List[str]:
        """Determine the order to process entities based on dependencies."""
        ordered = []
        remaining = set(entity_names)
        
        while remaining:
            # Find entities with no unprocessed dependencies
            ready = []
            for entity_name in remaining:
                entity_def = self.entity_registry.get_entity(entity_name)
                if not entity_def:
                    continue
                
                dependencies = set()
                for rel in entity_def.relationships:
                    if rel.type.value in ['many_to_one', 'one_to_one']:
                        dependencies.add(rel.entity)
                
                # Check if all dependencies are already processed or not in our target set
                unprocessed_deps = dependencies & remaining
                if not unprocessed_deps:
                    ready.append(entity_name)
            
            if not ready:
                # Circular dependency or missing entity - just pick one
                ready = [list(remaining)[0]]
            
            ordered.extend(ready)
            remaining -= set(ready)
        
        return ordered
    
    def _generate_entity_data(
        self, 
        entity_def, 
        requirement: EntityRequirement,
        entity_data_cache: Dict[str, pd.DataFrame],
        anonymize: bool
    ) -> pd.DataFrame:
        """Generate data for a specific entity."""
        
        # Try to get data from sources first
        source_data = self._get_source_data(entity_def, requirement)
        
        if not source_data.empty and len(source_data) >= requirement.count:
            # We have enough source data, sample from it
            sampled_data = source_data.sample(n=requirement.count, replace=False)
        elif not source_data.empty:
            # We have some source data but not enough, augment with synthetic data
            synthetic_count = requirement.count - len(source_data)
            synthetic_data = self._generate_synthetic_data(
                entity_def, 
                synthetic_count, 
                source_data
            )
            sampled_data = pd.concat([source_data, synthetic_data], ignore_index=True)
        else:
            # No source data, generate all synthetic
            sampled_data = self._generate_synthetic_data(
                entity_def, 
                requirement.count
            )
        
        # Apply relationships if required
        if requirement.include_related:
            sampled_data = self._apply_relationships(
                sampled_data, 
                entity_def, 
                entity_data_cache,
                requirement.related_depth
            )
        
        # Apply anonymization if required
        if anonymize:
            sampled_data = self._anonymize_data(sampled_data, entity_def)
        
        return sampled_data
    
    def _get_source_data(self, entity_def, requirement: EntityRequirement) -> pd.DataFrame:
        """Get data from entity sources based on criteria."""
        all_data = []
        
        for source in entity_def.sources:
            connector = self._get_connector(source)
            
            # Build query from criteria
            query = {
                'table_name': source.table or '',
                'filters': {},
                'limit': requirement.count * 2  # Get more than needed for sampling
            }
            
            # Convert criteria to filters
            for criteria in requirement.criteria:
                filter_dict = {
                    'operator': criteria.operator,
                    'value': criteria.value,
                    'values': criteria.values,
                    'range': criteria.range
                }
                query['filters'][criteria.field] = filter_dict
            
            try:
                with connector:
                    data = connector.query_data(query)
                    if not data.empty:
                        all_data.append(data)
            except Exception as e:
                print(f"Warning: Failed to get data from source {source.type}: {e}")
                continue
        
        return pd.concat(all_data, ignore_index=True) if all_data else pd.DataFrame()
    
    def _generate_synthetic_data(
        self, 
        entity_def, 
        count: int, 
        sample_data: Optional[pd.DataFrame] = None
    ) -> pd.DataFrame:
        """Generate synthetic data based on entity schema and sample data."""
        
        if sample_data is not None and not sample_data.empty:
            # Use sample data to guide synthetic generation
            return self._generate_from_sample(entity_def, count, sample_data)
        else:
            # Generate from schema or basic patterns
            return self._generate_from_schema(entity_def, count)
    
    def _generate_from_sample(self, entity_def, count: int, sample_data: pd.DataFrame) -> pd.DataFrame:
        """Generate synthetic data based on sample data patterns."""
        synthetic_data = {}
        
        for column in sample_data.columns:
            column_data = sample_data[column].dropna()
            
            if column_data.empty:
                synthetic_data[column] = [None] * count
                continue
            
            # Determine generation strategy based on data type and patterns
            if column_data.dtype == 'object':
                if column.lower().endswith('_id') or column.lower() == 'id':
                    # Generate IDs
                    synthetic_data[column] = [str(uuid.uuid4()) for _ in range(count)]
                elif '@' in str(column_data.iloc[0]):
                    # Generate emails
                    synthetic_data[column] = [self.faker.email() for _ in range(count)]
                else:
                    # Sample from existing values with some variation
                    unique_values = column_data.unique()
                    if len(unique_values) < count:
                        # Add some faker-generated values
                        synthetic_values = []
                        for _ in range(count):
                            if random.random() < 0.7 and len(unique_values) > 0:
                                synthetic_values.append(random.choice(unique_values))
                            else:
                                synthetic_values.append(self.faker.word())
                        synthetic_data[column] = synthetic_values
                    else:
                        synthetic_data[column] = random.choices(unique_values, k=count)
            
            elif column_data.dtype in ['int64', 'float64']:
                # Generate numeric data based on distribution
                mean_val = column_data.mean()
                std_val = column_data.std()
                min_val = column_data.min()
                max_val = column_data.max()
                
                if std_val == 0:
                    synthetic_data[column] = [mean_val] * count
                else:
                    # Generate normal distribution within bounds
                    values = []
                    for _ in range(count):
                        val = random.normalvariate(mean_val, std_val)
                        val = max(min_val, min(max_val, val))
                        if column_data.dtype == 'int64':
                            val = int(val)
                        values.append(val)
                    synthetic_data[column] = values
            
            else:
                # Default: sample from existing values
                synthetic_data[column] = random.choices(column_data.tolist(), k=count)
        
        return pd.DataFrame(synthetic_data)
    
    def _generate_from_schema(self, entity_def, count: int) -> pd.DataFrame:
        """Generate synthetic data from entity schema definition."""
        synthetic_data = {}
        
        if entity_def.entity_schema:
            for field_name, field_info in entity_def.entity_schema.items():
                if field_name.lower().endswith('_id') or field_name.lower() == 'id':
                    synthetic_data[field_name] = [str(uuid.uuid4()) for _ in range(count)]
                elif 'email' in field_name.lower():
                    synthetic_data[field_name] = [self.faker.email() for _ in range(count)]
                elif 'name' in field_name.lower():
                    synthetic_data[field_name] = [self.faker.name() for _ in range(count)]
                elif 'address' in field_name.lower():
                    synthetic_data[field_name] = [self.faker.address() for _ in range(count)]
                elif 'phone' in field_name.lower():
                    synthetic_data[field_name] = [self.faker.phone_number() for _ in range(count)]
                elif field_info.get('type') == 'int64':
                    synthetic_data[field_name] = [self.faker.random_int(min=1, max=1000) for _ in range(count)]
                elif field_info.get('type') == 'float64':
                    synthetic_data[field_name] = [self.faker.random.uniform(0, 1000) for _ in range(count)]
                else:
                    synthetic_data[field_name] = [self.faker.word() for _ in range(count)]
        else:
            # Basic default schema
            synthetic_data = {
                'id': [str(uuid.uuid4()) for _ in range(count)],
                'name': [self.faker.name() for _ in range(count)],
                'created_at': [self.faker.date_time() for _ in range(count)]
            }
        
        return pd.DataFrame(synthetic_data)
    
    def _apply_relationships(
        self, 
        data: pd.DataFrame, 
        entity_def, 
        entity_data_cache: Dict[str, pd.DataFrame],
        depth: int
    ) -> pd.DataFrame:
        """Apply relationship constraints to the generated data."""
        
        if depth <= 0:
            return data
        
        for relationship in entity_def.relationships:
            related_entity_name = relationship.entity
            foreign_key = relationship.foreign_key
            
            if related_entity_name in entity_data_cache:
                related_data = entity_data_cache[related_entity_name]
                
                if relationship.type.value == 'many_to_one':
                    # Each record should reference an existing related record
                    if not related_data.empty:
                        related_ids = related_data.iloc[:, 0].tolist()  # Assume first column is ID
                        data[foreign_key] = random.choices(related_ids, k=len(data))
                
                elif relationship.type.value == 'one_to_many':
                    # Related records should reference this entity
                    # This is handled when processing the related entity
                    pass
        
        return data
    
    def _anonymize_data(self, data: pd.DataFrame, entity_def) -> pd.DataFrame:
        """Apply anonymization rules to sensitive data."""
        anonymized_data = data.copy()
        
        # Define sensitive field patterns
        sensitive_patterns = {
            'email': lambda x: self.faker.email(),
            'phone': lambda x: self.faker.phone_number(),
            'ssn': lambda x: self.faker.ssn(),
            'credit_card': lambda x: self.faker.credit_card_number(),
            'name': lambda x: self.faker.name(),
            'address': lambda x: self.faker.address()
        }
        
        for column in anonymized_data.columns:
            column_lower = column.lower()
            
            for pattern, generator in sensitive_patterns.items():
                if pattern in column_lower:
                    anonymized_data[column] = [generator(x) for x in anonymized_data[column]]
                    break
        
        return anonymized_data
    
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


