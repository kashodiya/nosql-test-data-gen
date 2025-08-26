
from typing import Dict, List, Optional, Set
from src.core.models import BusinessEntity, EntityRelationship, RelationshipType
import yaml
import json
from pathlib import Path


class EntityRegistry:
    """Central registry for managing business entities and their relationships."""
    
    def __init__(self):
        self._entities: Dict[str, BusinessEntity] = {}
        self._relationship_graph: Dict[str, Set[str]] = {}
    
    def register_entity(self, entity: BusinessEntity) -> None:
        """Register a new business entity."""
        self._entities[entity.name] = entity
        self._update_relationship_graph(entity)
    
    def get_entity(self, entity_name: str) -> Optional[BusinessEntity]:
        """Retrieve entity definition by name."""
        return self._entities.get(entity_name)
    
    def list_entities(self) -> List[str]:
        """List all registered entity names."""
        return list(self._entities.keys())
    
    def get_related_entities(self, entity_name: str, depth: int = 1) -> Set[str]:
        """Get all entities related to the given entity up to specified depth."""
        if entity_name not in self._entities:
            return set()
        
        related = set()
        current_level = {entity_name}
        
        for _ in range(depth):
            next_level = set()
            for entity in current_level:
                if entity in self._relationship_graph:
                    next_level.update(self._relationship_graph[entity])
            
            related.update(next_level)
            current_level = next_level - related
            
            if not current_level:
                break
        
        return related
    
    def validate_entity_graph(self) -> List[str]:
        """Validate referential integrity of the entity graph."""
        errors = []
        
        for entity_name, entity in self._entities.items():
            for relationship in entity.relationships:
                target_entity = relationship.entity
                
                # Check if target entity exists
                if target_entity not in self._entities:
                    errors.append(f"Entity '{entity_name}' references non-existent entity '{target_entity}'")
                    continue
                
                # Check for reciprocal relationships
                target_entity_obj = self._entities[target_entity]
                reciprocal_found = False
                
                for target_rel in target_entity_obj.relationships:
                    if target_rel.entity == entity_name:
                        reciprocal_found = True
                        # Validate relationship consistency
                        if not self._is_reciprocal_relationship(relationship.type, target_rel.type):
                            errors.append(
                                f"Inconsistent relationship between '{entity_name}' and '{target_entity}': "
                                f"{relationship.type} vs {target_rel.type}"
                            )
                        break
                
                if not reciprocal_found:
                    errors.append(
                        f"Missing reciprocal relationship: '{target_entity}' should reference '{entity_name}'"
                    )
        
        return errors
    
    def discover_relationships(self) -> List[EntityRelationship]:
        """Auto-discover potential relationships between entities based on common fields."""
        discovered = []
        
        for entity1_name, entity1 in self._entities.items():
            for entity2_name, entity2 in self._entities.items():
                if entity1_name == entity2_name:
                    continue
                
                # Check for common fields that might indicate relationships
                if entity1.entity_schema and entity2.entity_schema:
                    common_fields = set(entity1.entity_schema.keys()) & set(entity2.entity_schema.keys())
                    
                    for field in common_fields:
                        if field.endswith('_id') or field == 'id':
                            # Potential foreign key relationship
                            relationship = EntityRelationship(
                                entity=entity2_name,
                                type=RelationshipType.MANY_TO_ONE,
                                foreign_key=field,
                                description=f"Auto-discovered relationship via {field}"
                            )
                            discovered.append(relationship)
        
        return discovered
    
    def load_from_yaml(self, file_path: str) -> None:
        """Load entity definitions from YAML file."""
        with open(file_path, 'r') as file:
            data = yaml.safe_load(file)
        
        if 'entities' in data:
            for entity_name, entity_data in data['entities'].items():
                entity = self._parse_entity_from_dict(entity_name, entity_data)
                self.register_entity(entity)
    
    def save_to_yaml(self, file_path: str) -> None:
        """Save entity definitions to YAML file."""
        data = {'entities': {}}
        
        for entity_name, entity in self._entities.items():
            data['entities'][entity_name] = {
                'description': entity.description,
                'sources': [source.dict() for source in entity.sources],
                'relationships': [rel.dict() for rel in entity.relationships]
            }
        
        with open(file_path, 'w') as file:
            yaml.dump(data, file, default_flow_style=False, indent=2)
    
    def _update_relationship_graph(self, entity: BusinessEntity) -> None:
        """Update the relationship graph when an entity is registered."""
        if entity.name not in self._relationship_graph:
            self._relationship_graph[entity.name] = set()
        
        for relationship in entity.relationships:
            self._relationship_graph[entity.name].add(relationship.entity)
    
    def _is_reciprocal_relationship(self, rel1: RelationshipType, rel2: RelationshipType) -> bool:
        """Check if two relationship types are reciprocal."""
        reciprocal_pairs = {
            (RelationshipType.ONE_TO_MANY, RelationshipType.MANY_TO_ONE),
            (RelationshipType.MANY_TO_ONE, RelationshipType.ONE_TO_MANY),
            (RelationshipType.ONE_TO_ONE, RelationshipType.ONE_TO_ONE),
            (RelationshipType.MANY_TO_MANY, RelationshipType.MANY_TO_MANY)
        }
        
        return (rel1, rel2) in reciprocal_pairs
    
    def _parse_entity_from_dict(self, name: str, data: dict) -> BusinessEntity:
        """Parse entity from dictionary representation."""
        from src.core.models import DataSource, DataSourceType
        
        sources = []
        for source_data in data.get('sources', []):
            source = DataSource(
                type=DataSourceType(source_data['type']),
                connection_params=source_data.get('connection_params', {}),
                table=source_data.get('table'),
                bucket=source_data.get('bucket'),
                prefix=source_data.get('prefix'),
                format=source_data.get('format'),
                primary_key=source_data.get('primary_key')
            )
            sources.append(source)
        
        relationships = []
        for rel_data in data.get('relationships', []):
            relationship = EntityRelationship(
                entity=rel_data['entity'],
                type=RelationshipType(rel_data['type']),
                foreign_key=rel_data['foreign_key'],
                description=rel_data.get('description')
            )
            relationships.append(relationship)
        
        return BusinessEntity(
            name=name,
            description=data['description'],
            sources=sources,
            relationships=relationships,
            entity_schema=data.get('schema')
        )

