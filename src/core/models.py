from typing import Dict, List, Optional, Any, Union
from pydantic import BaseModel, Field
from enum import Enum
import uuid
from datetime import datetime


class DataSourceType(str, Enum):
    S3 = "s3"
    DYNAMODB = "dynamodb"


class RelationshipType(str, Enum):
    ONE_TO_ONE = "one_to_one"
    ONE_TO_MANY = "one_to_many"
    MANY_TO_ONE = "many_to_one"
    MANY_TO_MANY = "many_to_many"


class DataSource(BaseModel):
    type: DataSourceType
    connection_params: Dict[str, Any]
    table: Optional[str] = None
    bucket: Optional[str] = None
    prefix: Optional[str] = None
    format: Optional[str] = None
    primary_key: Optional[str] = None


class EntityRelationship(BaseModel):
    entity: str
    type: RelationshipType
    foreign_key: str
    description: Optional[str] = None


class BusinessEntity(BaseModel):
    name: str
    description: str
    sources: List[DataSource]
    relationships: List[EntityRelationship] = []
    entity_schema: Optional[Dict[str, Any]] = None
    created_at: datetime = Field(default_factory=datetime.utcnow)
    updated_at: datetime = Field(default_factory=datetime.utcnow)


class GenerationCriteria(BaseModel):
    field: str
    value: Optional[Any] = None
    values: Optional[List[Any]] = None
    range: Optional[str] = None
    operator: str = "eq"


class EntityRequirement(BaseModel):
    count: int
    criteria: List[GenerationCriteria] = []
    include_related: bool = True
    related_depth: int = 1


class FunctionalTestSpec(BaseModel):
    name: str
    description: Optional[str] = None
    entities: Dict[str, EntityRequirement]
    output_format: str = "json"
    anonymize: bool = True
    created_at: datetime = Field(default_factory=datetime.utcnow)


class LoadTestSpec(BaseModel):
    name: str
    description: Optional[str] = None
    volume: int
    entities: Dict[str, Dict[str, Any]]
    distribution: str = "normal"
    pattern_source: Optional[str] = None
    data_variance: float = 0.2
    relationships_maintained: bool = True
    created_at: datetime = Field(default_factory=datetime.utcnow)


class GenerationJob(BaseModel):
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    name: str
    type: str  # "functional" or "load"
    spec: Union[FunctionalTestSpec, LoadTestSpec]
    status: str = "pending"
    progress: float = 0.0
    result_location: Optional[str] = None
    error_message: Optional[str] = None
    created_at: datetime = Field(default_factory=datetime.utcnow)
    started_at: Optional[datetime] = None
    completed_at: Optional[datetime] = None


class DataPattern(BaseModel):
    entity: str
    field: str
    pattern_type: str  # "distribution", "format", "range", etc.
    pattern_data: Dict[str, Any]
    confidence: float
    sample_size: int
    discovered_at: datetime = Field(default_factory=datetime.utcnow)
