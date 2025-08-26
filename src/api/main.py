


from fastapi import FastAPI, HTTPException, BackgroundTasks
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse
from typing import Dict, List, Any, Optional
import uvicorn
import json
import os
from datetime import datetime

from src.core.models import (
    BusinessEntity, FunctionalTestSpec, LoadTestSpec, 
    GenerationJob, DataSource, EntityRelationship
)
from src.entities.registry import EntityRegistry
from src.generators.functional_generator import FunctionalTestGenerator
from src.generators.load_generator import LoadTestGenerator
from src.config.settings import Settings

app = FastAPI(
    title="Test Data Generation System",
    description="API for generating realistic test datasets from business entities",
    version="1.0.0"
)

# Enable CORS
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Global instances
settings = Settings()
entity_registry = EntityRegistry()
functional_generator = FunctionalTestGenerator(entity_registry)
load_generator = LoadTestGenerator(entity_registry)

# In-memory job storage (in production, use a proper database)
jobs_storage: Dict[str, GenerationJob] = {}

# Serve static files
app.mount("/web", StaticFiles(directory="web"), name="web")

@app.get("/")
async def serve_index():
    """Serve the web interface at root."""
    return FileResponse("web/index.html")

@app.on_event("startup")
async def startup_event():
    """Initialize the application on startup."""
    # Load default entities if available
    entities_file = "config/entities.yaml"
    if os.path.exists(entities_file):
        try:
            entity_registry.load_from_yaml(entities_file)
            print(f"Loaded entities from {entities_file}")
        except Exception as e:
            print(f"Warning: Failed to load entities: {e}")


@app.get("/")
async def root():
    """Root endpoint with API information."""
    return {
        "message": "Test Data Generation System API",
        "version": "1.0.0",
        "endpoints": {
            "entities": "/entities",
            "functional_generation": "/generate/functional",
            "load_generation": "/generate/load",
            "jobs": "/jobs"
        }
    }


# Entity Management Endpoints

@app.get("/entities", response_model=List[str])
async def list_entities():
    """List all registered business entities."""
    return entity_registry.list_entities()


@app.get("/entities/{entity_name}", response_model=BusinessEntity)
async def get_entity(entity_name: str):
    """Get details of a specific business entity."""
    entity = entity_registry.get_entity(entity_name)
    if not entity:
        raise HTTPException(status_code=404, detail=f"Entity '{entity_name}' not found")
    return entity


@app.post("/entities", response_model=Dict[str, str])
async def register_entity(entity: BusinessEntity):
    """Register a new business entity."""
    try:
        entity_registry.register_entity(entity)
        return {"message": f"Entity '{entity.name}' registered successfully"}
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.get("/entities/{entity_name}/related")
async def get_related_entities(entity_name: str, depth: int = 1):
    """Get entities related to the specified entity."""
    if not entity_registry.get_entity(entity_name):
        raise HTTPException(status_code=404, detail=f"Entity '{entity_name}' not found")
    
    related = entity_registry.get_related_entities(entity_name, depth)
    return {"entity": entity_name, "related_entities": list(related), "depth": depth}


@app.get("/entities/validate")
async def validate_entity_graph():
    """Validate the integrity of the entity relationship graph."""
    errors = entity_registry.validate_entity_graph()
    return {
        "valid": len(errors) == 0,
        "errors": errors
    }


@app.post("/entities/discover-relationships")
async def discover_relationships():
    """Auto-discover potential relationships between entities."""
    discovered = entity_registry.discover_relationships()
    return {
        "discovered_relationships": [rel.dict() for rel in discovered],
        "count": len(discovered)
    }


# Data Generation Endpoints

@app.post("/generate/functional", response_model=Dict[str, str])
async def generate_functional_test_data(
    spec: FunctionalTestSpec,
    background_tasks: BackgroundTasks
):
    """Generate functional test data based on specification."""
    
    # Validate entities exist
    for entity_name in spec.entities.keys():
        if not entity_registry.get_entity(entity_name):
            raise HTTPException(
                status_code=400, 
                detail=f"Entity '{entity_name}' not found in registry"
            )
    
    # Create job
    job = GenerationJob(
        name=spec.name,
        type="functional",
        spec=spec,
        status="pending"
    )
    
    jobs_storage[job.id] = job
    
    # Start generation in background
    background_tasks.add_task(
        _execute_functional_generation,
        job.id,
        spec
    )
    
    return {
        "job_id": job.id,
        "message": f"Functional test data generation started for '{spec.name}'"
    }


@app.post("/generate/load", response_model=Dict[str, str])
async def generate_load_test_data(
    spec: LoadTestSpec,
    background_tasks: BackgroundTasks
):
    """Generate load test data based on specification."""
    
    # Validate entities exist
    for entity_name in spec.entities.keys():
        if not entity_registry.get_entity(entity_name):
            raise HTTPException(
                status_code=400, 
                detail=f"Entity '{entity_name}' not found in registry"
            )
    
    # Create job
    job = GenerationJob(
        name=spec.name,
        type="load",
        spec=spec,
        status="pending"
    )
    
    jobs_storage[job.id] = job
    
    # Start generation in background
    background_tasks.add_task(
        _execute_load_generation,
        job.id,
        spec
    )
    
    return {
        "job_id": job.id,
        "message": f"Load test data generation started for '{spec.name}'"
    }


# Job Management Endpoints

@app.get("/jobs", response_model=List[GenerationJob])
async def list_jobs():
    """List all generation jobs."""
    return list(jobs_storage.values())


@app.get("/jobs/{job_id}", response_model=GenerationJob)
async def get_job(job_id: str):
    """Get details of a specific generation job."""
    if job_id not in jobs_storage:
        raise HTTPException(status_code=404, detail=f"Job '{job_id}' not found")
    return jobs_storage[job_id]


@app.delete("/jobs/{job_id}")
async def delete_job(job_id: str):
    """Delete a generation job."""
    if job_id not in jobs_storage:
        raise HTTPException(status_code=404, detail=f"Job '{job_id}' not found")
    
    job = jobs_storage[job_id]
    if job.status == "running":
        raise HTTPException(status_code=400, detail="Cannot delete running job")
    
    del jobs_storage[job_id]
    return {"message": f"Job '{job_id}' deleted successfully"}


@app.get("/jobs/{job_id}/result")
async def get_job_result(job_id: str):
    """Get the result of a completed generation job."""
    if job_id not in jobs_storage:
        raise HTTPException(status_code=404, detail=f"Job '{job_id}' not found")
    
    job = jobs_storage[job_id]
    
    if job.status != "completed":
        raise HTTPException(
            status_code=400, 
            detail=f"Job is not completed. Current status: {job.status}"
        )
    
    if not job.result_location:
        raise HTTPException(status_code=404, detail="Job result not found")
    
    try:
        with open(job.result_location, 'r') as f:
            result = json.load(f)
        return result
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to load result: {e}")


# Configuration Endpoints

@app.get("/config/entities/export")
async def export_entities():
    """Export entity definitions as YAML."""
    try:
        # Save to temporary file and return content
        temp_file = "/tmp/entities_export.yaml"
        entity_registry.save_to_yaml(temp_file)
        
        with open(temp_file, 'r') as f:
            content = f.read()
        
        os.remove(temp_file)
        
        return {"yaml_content": content}
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to export entities: {e}")


@app.post("/config/entities/import")
async def import_entities(yaml_content: Dict[str, str]):
    """Import entity definitions from YAML."""
    try:
        # Save content to temporary file and load
        temp_file = "/tmp/entities_import.yaml"
        
        with open(temp_file, 'w') as f:
            f.write(yaml_content["yaml_content"])
        
        entity_registry.load_from_yaml(temp_file)
        os.remove(temp_file)
        
        return {"message": "Entities imported successfully"}
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"Failed to import entities: {e}")


# Health Check

@app.get("/health")
async def health_check():
    """Health check endpoint."""
    return {
        "status": "healthy",
        "timestamp": datetime.utcnow().isoformat(),
        "entities_count": len(entity_registry.list_entities()),
        "active_jobs": len([j for j in jobs_storage.values() if j.status == "running"])
    }


# Background Tasks

async def _execute_functional_generation(job_id: str, spec: FunctionalTestSpec):
    """Execute functional test data generation in background."""
    job = jobs_storage[job_id]
    
    try:
        job.status = "running"
        job.started_at = datetime.utcnow()
        job.progress = 0.1
        
        # Generate data
        result_data = functional_generator.generate(spec)
        
        job.progress = 0.8
        
        # Save result
        result_file = f"/tmp/functional_result_{job_id}.json"
        
        # Convert DataFrames to JSON-serializable format
        json_result = {}
        for entity_name, df in result_data.items():
            json_result[entity_name] = df.to_dict('records')
        
        with open(result_file, 'w') as f:
            json.dump(json_result, f, indent=2, default=str)
        
        job.result_location = result_file
        job.status = "completed"
        job.progress = 1.0
        job.completed_at = datetime.utcnow()
        
    except Exception as e:
        job.status = "failed"
        job.error_message = str(e)
        job.completed_at = datetime.utcnow()


async def _execute_load_generation(job_id: str, spec: LoadTestSpec):
    """Execute load test data generation in background."""
    job = jobs_storage[job_id]
    
    try:
        job.status = "running"
        job.started_at = datetime.utcnow()
        job.progress = 0.1
        
        # Generate data
        result_data = load_generator.generate(spec)
        
        job.progress = 0.8
        
        # Save result
        result_file = f"/tmp/load_result_{job_id}.json"
        
        # Convert DataFrames to JSON-serializable format
        json_result = {}
        for entity_name, df in result_data.items():
            # For large datasets, save summary instead of full data
            if len(df) > 10000:
                json_result[entity_name] = {
                    "summary": {
                        "record_count": len(df),
                        "columns": list(df.columns),
                        "sample_records": df.head(100).to_dict('records')
                    }
                }
            else:
                json_result[entity_name] = df.to_dict('records')
        
        with open(result_file, 'w') as f:
            json.dump(json_result, f, indent=2, default=str)
        
        job.result_location = result_file
        job.status = "completed"
        job.progress = 1.0
        job.completed_at = datetime.utcnow()
        
    except Exception as e:
        job.status = "failed"
        job.error_message = str(e)
        job.completed_at = datetime.utcnow()


if __name__ == "__main__":
    uvicorn.run(
        "src.api.main:app",
        host="0.0.0.0",
        port=52712,
        reload=True
    )



