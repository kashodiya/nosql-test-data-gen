



import pytest
import tempfile
import os
from src.entities.registry import EntityRegistry
from src.core.models import BusinessEntity, DataSource, EntityRelationship, DataSourceType, RelationshipType


class TestEntityRegistry:
    """Test cases for the EntityRegistry class."""
    
    def setup_method(self):
        """Set up test fixtures."""
        self.registry = EntityRegistry()
    
    def test_register_and_get_entity(self):
        """Test registering and retrieving entities."""
        # Create test entity
        entity = BusinessEntity(
            name="test_customer",
            description="Test customer entity",
            sources=[
                DataSource(
                    type=DataSourceType.DYNAMODB,
                    connection_params={"region": "us-east-1"},
                    table="customers",
                    primary_key="customer_id"
                )
            ]
        )
        
        # Register entity
        self.registry.register_entity(entity)
        
        # Retrieve entity
        retrieved = self.registry.get_entity("test_customer")
        
        assert retrieved is not None
        assert retrieved.name == "test_customer"
        assert retrieved.description == "Test customer entity"
        assert len(retrieved.sources) == 1
        assert retrieved.sources[0].type == DataSourceType.DYNAMODB
    
    def test_list_entities(self):
        """Test listing all entities."""
        # Initially empty
        assert self.registry.list_entities() == []
        
        # Add entities
        entity1 = BusinessEntity(name="entity1", description="First entity", sources=[])
        entity2 = BusinessEntity(name="entity2", description="Second entity", sources=[])
        
        self.registry.register_entity(entity1)
        self.registry.register_entity(entity2)
        
        entities = self.registry.list_entities()
        assert len(entities) == 2
        assert "entity1" in entities
        assert "entity2" in entities
    
    def test_get_related_entities(self):
        """Test getting related entities."""
        # Create entities with relationships
        customer = BusinessEntity(
            name="customer",
            description="Customer entity",
            sources=[],
            relationships=[
                EntityRelationship(
                    entity="order",
                    type=RelationshipType.ONE_TO_MANY,
                    foreign_key="customer_id"
                )
            ]
        )
        
        order = BusinessEntity(
            name="order",
            description="Order entity",
            sources=[],
            relationships=[
                EntityRelationship(
                    entity="customer",
                    type=RelationshipType.MANY_TO_ONE,
                    foreign_key="customer_id"
                ),
                EntityRelationship(
                    entity="order_item",
                    type=RelationshipType.ONE_TO_MANY,
                    foreign_key="order_id"
                )
            ]
        )
        
        order_item = BusinessEntity(
            name="order_item",
            description="Order item entity",
            sources=[],
            relationships=[
                EntityRelationship(
                    entity="order",
                    type=RelationshipType.MANY_TO_ONE,
                    foreign_key="order_id"
                )
            ]
        )
        
        # Register entities
        self.registry.register_entity(customer)
        self.registry.register_entity(order)
        self.registry.register_entity(order_item)
        
        # Test depth 1 relationships
        related = self.registry.get_related_entities("customer", depth=1)
        assert "order" in related
        assert "order_item" not in related  # Should not be included at depth 1
        
        # Test depth 2 relationships
        related = self.registry.get_related_entities("customer", depth=2)
        assert "order" in related
        assert "order_item" in related  # Should be included at depth 2
    
    def test_validate_entity_graph(self):
        """Test entity graph validation."""
        # Create valid entities
        customer = BusinessEntity(
            name="customer",
            description="Customer entity",
            sources=[],
            relationships=[
                EntityRelationship(
                    entity="order",
                    type=RelationshipType.ONE_TO_MANY,
                    foreign_key="customer_id"
                )
            ]
        )
        
        order = BusinessEntity(
            name="order",
            description="Order entity",
            sources=[],
            relationships=[
                EntityRelationship(
                    entity="customer",
                    type=RelationshipType.MANY_TO_ONE,
                    foreign_key="customer_id"
                )
            ]
        )
        
        self.registry.register_entity(customer)
        self.registry.register_entity(order)
        
        # Should be valid
        errors = self.registry.validate_entity_graph()
        assert len(errors) == 0
        
        # Add invalid relationship
        invalid_entity = BusinessEntity(
            name="invalid",
            description="Invalid entity",
            sources=[],
            relationships=[
                EntityRelationship(
                    entity="nonexistent",
                    type=RelationshipType.MANY_TO_ONE,
                    foreign_key="nonexistent_id"
                )
            ]
        )
        
        self.registry.register_entity(invalid_entity)
        
        # Should have errors
        errors = self.registry.validate_entity_graph()
        assert len(errors) > 0
        assert any("nonexistent" in error for error in errors)
    
    def test_yaml_export_import(self):
        """Test exporting and importing entities to/from YAML."""
        # Create test entities
        customer = BusinessEntity(
            name="customer",
            description="Customer entity",
            sources=[
                DataSource(
                    type=DataSourceType.DYNAMODB,
                    connection_params={"region": "us-east-1"},
                    table="customers",
                    primary_key="customer_id"
                )
            ],
            relationships=[
                EntityRelationship(
                    entity="order",
                    type=RelationshipType.ONE_TO_MANY,
                    foreign_key="customer_id"
                )
            ]
        )
        
        self.registry.register_entity(customer)
        
        # Export to YAML
        with tempfile.NamedTemporaryFile(mode='w', suffix='.yaml', delete=False) as f:
            temp_file = f.name
        
        try:
            self.registry.save_to_yaml(temp_file)
            
            # Create new registry and import
            new_registry = EntityRegistry()
            new_registry.load_from_yaml(temp_file)
            
            # Verify import
            imported_entity = new_registry.get_entity("customer")
            assert imported_entity is not None
            assert imported_entity.name == "customer"
            assert imported_entity.description == "Customer entity"
            assert len(imported_entity.sources) == 1
            assert len(imported_entity.relationships) == 1
            
        finally:
            os.unlink(temp_file)
    
    def test_nonexistent_entity(self):
        """Test retrieving non-existent entity."""
        result = self.registry.get_entity("nonexistent")
        assert result is None
    
    def test_discover_relationships(self):
        """Test auto-discovery of relationships."""
        # Create entities with common fields
        customer = BusinessEntity(
            name="customer",
            description="Customer entity",
            sources=[],
            entity_schema={
                "customer_id": {"type": "string"},
                "name": {"type": "string"}
            }
        )
        
        order = BusinessEntity(
            name="order",
            description="Order entity",
            sources=[],
            entity_schema={
                "order_id": {"type": "string"},
                "customer_id": {"type": "string"},  # Common field
                "total": {"type": "float"}
            }
        )
        
        self.registry.register_entity(customer)
        self.registry.register_entity(order)
        
        # Discover relationships
        discovered = self.registry.discover_relationships()
        
        # Should find relationship based on customer_id
        assert len(discovered) > 0
        customer_id_relationships = [
            rel for rel in discovered 
            if rel.foreign_key == "customer_id"
        ]
        assert len(customer_id_relationships) > 0




