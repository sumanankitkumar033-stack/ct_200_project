from __future__ import annotations
from typing import Optional
from pydantic import BaseModel, ConfigDict


class NodeSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    logical_id: str
    heading: str
    level: int
    node_type: str
    numbering_raw: Optional[str] = None
    content_hash: str


class NodeDetail(NodeSummary):
    body_text: str
    path: str
    parent_id: Optional[str] = None
    children: list[NodeSummary] = []


class IngestRequest(BaseModel):
    document_name: str
    pdf_path: str


class IngestResponse(BaseModel):
    document_id: str
    version_id: str
    version_number: int
    node_count: int


class SelectionCreateRequest(BaseModel):
    document_id: str
    name: str
    node_ids: list[str]
    force_new: bool = False


class SelectionResponse(BaseModel):
    id: str
    name: str
    document_id: str
    node_ids: list[str]


class GenerateRequest(BaseModel):
    selection_id: str
    force_regenerate: bool = False


class SearchResponse(BaseModel):
    query: str
    version_number: int
    results: list[NodeSummary]
