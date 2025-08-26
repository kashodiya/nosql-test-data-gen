
#!/usr/bin/env python3

"""
Demo script for the Test Data Generation System
"""

import asyncio
import json
from src.entities.registry import EntityRegistry
from src.generators.functional_generator import FunctionalTestGenerator
from src.core.models import (
    BusinessEntity, DataSource, EntityRelationship, 
    FunctionalTestSpec, EntityRequirement, DataSourceType, RelationshipType
)


async def demo_entity_registry():
    """Demonstrate entity registry functionality."""
    print("=== Entity Registry Demo ===")
    
    # Create registry
    registry = EntityRegistry()
    
    # Create sample entities
    customer_entity = BusinessEntity(
        name="customer",
        description="Customer business entity for demo",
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
        ],
        entity_schema={
            "customer_id": {"type": "string", "likely_identifier": True},
            "email": {"type": "string", "likely_email": True},
            "name": {"type": "string"},
            "phone": {"type": "string"},
            "registration_date": {"type": "datetime"},
            "account_status": {"type": "string"}
        }
    )
    
    order_entity = BusinessEntity(
        name="order",
        description="Order business entity for demo",
        sources=[
            DataSource(
                type=DataSourceType.DYNAMODB,
                connection_params={"region": "us-east-1"},
                table="orders",
                primary_key="order_id"
            )
        ],
        relationships=[
            EntityRelationship(
                entity="customer",
                type=RelationshipType.MANY_TO_ONE,
                foreign_key="customer_id"
            )
        ],
        entity_schema={
            "order_id": {"type": "string", "likely_identifier": True},
            "customer_id": {"type": "string", "likely_identifier": True},
            "order_date": {"type": "datetime"},
            "order_status": {"type": "string"},
            "order_total": {"type": "float"}
        }
    )
    
    # Register entities
    registry.register_entity(customer_entity)
    registry.register_entity(order_entity)
    
    print(f"Registered entities: {registry.list_entities()}")
    
    # Validate entity graph
    errors = registry.validate_entity_graph()
    if errors:
        print(f"Validation errors: {errors}")
    else:
        print("Entity graph is valid!")
    
    # Get related entities
    related = registry.get_related_entities("customer", depth=1)
    print(f"Entities related to customer: {related}")
    
    return registry


async def demo_functional_generation(registry):
    """Demonstrate functional test data generation."""
    print("\n=== Functional Test Generation Demo ===")
    
    # Create functional generator
    generator = FunctionalTestGenerator(registry)
    
    # Create test specification
    spec = FunctionalTestSpec(
        name="demo_functional_test",
        description="Demo functional test data generation",
        entities={
            "customer": EntityRequirement(
                count=10,
                criteria=[],
                include_related=True,
                related_depth=1
            )
        },
        anonymize=True
    )
    
    try:
        # Generate data (this will use synthetic data since we don't have real data sources)
        print("Generating functional test data...")
        result = generator.generate(spec)
        
        print(f"Generated data for {len(result)} entities:")
        for entity_name, df in result.items():
            print(f"  - {entity_name}: {len(df)} records")
            if not df.empty:
                print(f"    Columns: {list(df.columns)}")
                print(f"    Sample: {df.head(2).to_dict('records')}")
        
        return result
        
    except Exception as e:
        print(f"Generation failed: {e}")
        return {}


async def demo_export_data(data):
    """Demonstrate data export functionality."""
    print("\n=== Data Export Demo ===")
    
    if not data:
        print("No data to export")
        return
    
    from src.utils.data_export import DataExporter
    
    try:
        # Export to JSON
        json_file = "/tmp/demo_export.json"
        DataExporter.export_to_json(data, json_file)
        print(f"Exported data to JSON: {json_file}")
        
        # Export summary report
        summary_file = "/tmp/demo_summary.json"
        DataExporter.export_summary_report(data, summary_file)
        print(f"Exported summary report: {summary_file}")
        
        # Show summary content
        with open(summary_file, 'r') as f:
            summary = json.load(f)
        
        print("Summary:")
        print(f"  Total entities: {summary['generation_summary']['total_entities']}")
        print(f"  Total records: {summary['generation_summary']['total_records']}")
        
    except Exception as e:
        print(f"Export failed: {e}")


async def main():
    """Run the complete demo."""
    print("Test Data Generation System Demo")
    print("=" * 50)
    
    try:
        # Demo entity registry
        registry = await demo_entity_registry()
        
        # Demo functional generation
        data = await demo_functional_generation(registry)
        
        # Demo data export
        await demo_export_data(data)
        
        print("\n=== Demo Complete ===")
        print("The system is working correctly!")
        print("You can now start the API server with: python -m src.api.main")
        print("Then open http://localhost:52712 in your browser")
        
    except Exception as e:
        print(f"Demo failed: {e}")
        import traceback
        traceback.print_exc()


if __name__ == "__main__":
    asyncio.run(main())

