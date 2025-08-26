


from pydantic import BaseModel
from typing import Optional


class Settings(BaseModel):
    """Application settings and configuration."""
    
    # API Settings
    api_host: str = "0.0.0.0"
    api_port: int = 52712
    debug: bool = True
    
    # Database Settings
    database_url: Optional[str] = None
    redis_url: Optional[str] = "redis://localhost:6379"
    
    # AWS Settings
    aws_access_key_id: Optional[str] = None
    aws_secret_access_key: Optional[str] = None
    aws_region: str = "us-east-1"
    
    # Generation Settings
    default_sample_size: int = 1000
    max_generation_volume: int = 1000000
    max_concurrent_jobs: int = 5
    
    # File Storage Settings
    temp_dir: str = "/tmp"
    results_retention_days: int = 7
    
    # Security Settings
    enable_auth: bool = False
    secret_key: Optional[str] = None
    
    class Config:
        env_file = ".env"
        case_sensitive = False


