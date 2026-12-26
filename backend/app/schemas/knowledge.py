"""
Knowledge Base Schemas
"""
from pydantic import BaseModel, Field, field_validator
from typing import List, Optional, Dict, Literal
from datetime import datetime


class ChunkBase(BaseModel):
    """Base chunk schema."""
    text: str = Field(..., description="Chunk text content")
    source: Optional[str] = Field(None, description="Source document name")
    metadata: Optional[Dict] = Field(default_factory=dict, description="Additional metadata")


class ChunkCreate(ChunkBase):
    """Schema for creating a chunk."""
    document_id: str = Field(..., description="Parent document ID")


class ChunkResponse(ChunkBase):
    """Schema for chunk response."""
    id: str
    document_id: str
    created_at: datetime

    class Config:
        from_attributes = True


class DocumentBase(BaseModel):
    """Base document schema."""
    name: str = Field(..., description="Document name")
    source_type: str = Field(..., description="Type: pdf, doc, url")


class DocumentCreate(DocumentBase):
    """Schema for creating a document."""
    file_path: Optional[str] = None


class DocumentResponse(DocumentBase):
    """Schema for document response."""
    id: str
    category: str
    chunk_count: int = 0
    status: str = "queued"  # queued, processing, completed, failed
    error: Optional[str] = None
    created_at: datetime
    processed_at: Optional[datetime] = None

    class Config:
        from_attributes = True


class KnowledgeSearchRequest(BaseModel):
    """Schema for knowledge base search request."""
    query: str = Field(..., min_length=1, max_length=500, description="Search query text")
    mode: Literal['local', 'auto', 'web'] = 'local'
    top_k: int = Field(default=5, description="Number of results to return", ge=1, le=20)
    source_filter: Optional[str] = Field(None, description="Filter by source")
    category: Optional[str] = Field(None, description="Filter by category (spin, solution_selling, etc.)")

    @field_validator('query')
    @classmethod
    def trim_query(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError('Search query must not be blank')
        return value


class KnowledgeSearchResult(BaseModel):
    """Schema for a single search result."""
    id: str
    text: str = Field(..., description="Chunk text content")
    source: str = Field(..., description="Source document name")
    document_id: Optional[str] = None
    score: float = Field(..., description="Relevance score (0-1)")
    metadata: Dict = Field(default_factory=dict, description="Additional metadata")


class WebSearchResult(BaseModel):
    title: str = ''
    url: str
    snippet: str = ''
    date: str = ''


class KnowledgeSearchResponse(BaseModel):
    """Schema for knowledge base search response."""
    results: List[KnowledgeSearchResult]
    query: str
    total: int
    web_results: List[WebSearchResult] = Field(default_factory=list)
    notices: List[str] = Field(default_factory=list)
    mode: Literal['local', 'auto', 'web'] = 'auto'
    # 检索路由的决策信息（mode='auto' 时由 search_router 填充）
    route: str = Field(default='local', description="internal/external/hybrid/none：本轮实际走了哪条路")
    sufficiency: int = Field(default=0, description="证据充分性 0-3，>=2 视为够用")
    route_reason: str = Field(default='', description="路由判断理由，便于排查")
    forbidden_web: bool = Field(default=False, description="是否因涉及第三方评价而被禁止联网")
    trace: List[str] = Field(default_factory=list, description="每一步的耗时与决策")
    # 五本书方法建议：一句可复制的回复 + 一个追问 + 方法出处（知识库搜索直接发起专项对练）
    method: Optional[Dict] = Field(default=None, description="推荐书籍方法与可直接使用的一句回复、下一步追问")
    privacy_notice: str = Field(default='', description="粘贴对话未联网/已脱敏等隐私提示")


class KnowledgeIngestRequest(BaseModel):
    """Schema for ingesting a new document."""
    file_path: str = Field(..., min_length=1, max_length=2048,
                           description="PDF path within KNOWLEDGE_DATA_DIR (relative paths recommended)")
    category: str = Field(..., min_length=1, max_length=128,
                          description="Category: spin, strategic_marketing, solution_selling")


class KnowledgeIngestResponse(BaseModel):
    """Schema for ingest response."""
    document_id: str
    status: str  # queued, processing, completed, failed
    chunk_count: int = 0
    message: str


class KnowledgeStats(BaseModel):
    """Schema for knowledge base statistics."""
    total_documents: int = 0
    total_chunks: int = 0
    documents_by_category: Dict[str, int] = {}
    chunks_by_source: Dict[str, int] = {}


class SPINQuestionRequest(BaseModel):
    """Schema for SPIN question generation request."""
    customer_industry: str = Field(..., description="Customer's industry")
    customer_scale: str = Field(..., description="Customer's company scale")
    pain_points: List[str] = Field(..., description="Customer's pain points")
    context: Optional[str] = Field(None, description="Additional context")


class SPINQuestionResponse(BaseModel):
    """Schema for SPIN question generation response."""
    situation_questions: List[str]
    problem_questions: List[str]
    implication_questions: List[str]
    need_payoff_questions: List[str]
    context_used: List[str] = Field(default_factory=list, description="Knowledge chunks used as context")


class ConversationContextRequest(BaseModel):
    """Schema for retrieving conversation context."""
    scenario_type: str = Field(..., description="Type of scenario")
    customer_profile: Dict = Field(..., description="Customer profile details")
    topic_focus: Optional[str] = Field(None, description="Specific topic to focus on")


class ConversationContextResponse(BaseModel):
    """Schema for conversation context retrieval."""
    relevant_knowledge: List[KnowledgeSearchResult]
    suggested_topics: List[str]
    talking_points: List[str] = Field(default_factory=list, description="Suggested talking points")
