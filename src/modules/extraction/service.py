"""Entity and relationship extraction using Gemini."""

from __future__ import annotations

import asyncio
from typing import Any

from pydantic import BaseModel, Field, ValidationError as PydanticValidationError

from src.config.gemini import get_gemini_client
from src.config.logging_config import get_logger
from src.types import DocumentChunk, EntityType, ExtractedEntity, ExtractedRelationship, RelationshipType

logger = get_logger(__name__)

# Prevent multiple concurrent chunks from hitting the Gemini API and exhausting rate limits simultaneously.
_gemini_semaphore = asyncio.Semaphore(2)

ENTITY_EXTRACTION_SYSTEM = """You are an entity extraction system for enterprise compliance documents.
Extract entities strictly from the provided text. Return valid JSON only.
Do not invent entities not present in the text."""

ENTITY_EXTRACTION_PROMPT = """Extract all entities from the following compliance document text.

Entity types (use exactly these): Country, Server, Employee, Department, Policy, Technology, Database, Application

Return JSON:
{{
  "entities": [
    {{
      "name": "entity name",
      "entity_type": "EntityType",
      "description": "brief description",
      "confidence": 0.0-1.0
    }}
  ]
}}

Text:
{text}
"""

RELATIONSHIP_EXTRACTION_SYSTEM = """You are a relationship extraction system for enterprise compliance knowledge graphs.
Extract relationships strictly from the provided text and entities. Return valid JSON only."""

RELATIONSHIP_EXTRACTION_PROMPT = """Given the following text and extracted entities, identify relationships.

Relationship types (use exactly these): stored_in, approved_by, belongs_to, regulated_by, uses, connected_to, encrypted_by, depends_on

Entities: {entities}

Return JSON:
{{
  "relationships": [
    {{
      "source_entity": "name",
      "source_type": "EntityType",
      "relationship_type": "relationship_type",
      "target_entity": "name",
      "target_type": "EntityType",
      "confidence": 0.0-1.0
    }}
  ]
}}

Text:
{text}
"""


class EntitySchema(BaseModel):
    name: str
    entity_type: str
    description: str | None = None
    confidence: float = Field(default=1.0, ge=0.0, le=1.0)


class EntitiesResponseSchema(BaseModel):
    entities: list[EntitySchema] = Field(default_factory=list)


class RelationshipSchema(BaseModel):
    source_entity: str
    source_type: str
    relationship_type: str
    target_entity: str
    target_type: str
    confidence: float = Field(default=1.0, ge=0.0, le=1.0)


class RelationshipsResponseSchema(BaseModel):
    relationships: list[RelationshipSchema] = Field(default_factory=list)


class ExtractionService:
    BATCH_SIZE = 15  # Combine 15 chunks (~7,500 tokens) into 1 Gemini API call

    async def extract_entities(self, chunks: list[DocumentChunk]) -> list[ExtractedEntity]:
        if not chunks:
            return []

        gemini = get_gemini_client()
        all_entities: list[ExtractedEntity] = []
        seen: set[str] = set()

        for i in range(0, len(chunks), self.BATCH_SIZE):
            chunk_batch = chunks[i : i + self.BATCH_SIZE]
            batch_chunk_ids = [c.chunk_id for c in chunk_batch]
            combined_text = "\n\n--- DOCUMENT SEGMENT ---\n\n".join(
                c.text[:4000] for c in chunk_batch
            )

            result = None
            async with _gemini_semaphore:
                result = await gemini.generate_json(
                    prompt=ENTITY_EXTRACTION_PROMPT.format(text=combined_text),
                    system_instruction=ENTITY_EXTRACTION_SYSTEM,
                )

            try:
                validated = EntitiesResponseSchema.model_validate(result or {})
                for entity in validated.entities:
                    key = f"{entity.name.lower()}:{entity.entity_type}"
                    if key in seen:
                        continue
                    seen.add(key)
                    try:
                        entity_type = EntityType(entity.entity_type)
                    except ValueError:
                        logger.warning("extraction.invalid_entity_type", entity_type=entity.entity_type)
                        continue
                    all_entities.append(
                        ExtractedEntity(
                            name=entity.name,
                            entity_type=entity_type,
                            description=entity.description,
                            source_chunk_ids=batch_chunk_ids,
                            confidence=entity.confidence,
                        )
                    )
            except PydanticValidationError as exc:
                logger.error("extraction.entity_schema_failed", batch_index=i // self.BATCH_SIZE, error=str(exc))
                raise RuntimeError(f"Entity validation failed on batch {i // self.BATCH_SIZE}: {exc}")

            if i + self.BATCH_SIZE < len(chunks):
                await asyncio.sleep(1.0)

        logger.info("extraction.entities_complete", entity_count=len(all_entities))
        return all_entities

    async def extract_relationships(
        self,
        chunks: list[DocumentChunk],
        entities: list[ExtractedEntity],
    ) -> list[ExtractedRelationship]:
        if not chunks or not entities:
            return []

        gemini = get_gemini_client()
        entity_names = {e.name.lower() for e in entities}
        all_relationships: list[ExtractedRelationship] = []
        seen: set[str] = set()

        entities_json = [{"name": e.name, "type": e.entity_type.value} for e in entities[:50]]

        for i in range(0, len(chunks), self.BATCH_SIZE):
            chunk_batch = chunks[i : i + self.BATCH_SIZE]
            batch_chunk_ids = [c.chunk_id for c in chunk_batch]
            combined_text = "\n\n--- DOCUMENT SEGMENT ---\n\n".join(
                c.text[:4000] for c in chunk_batch
            )

            result = None
            async with _gemini_semaphore:
                result = await gemini.generate_json(
                    prompt=RELATIONSHIP_EXTRACTION_PROMPT.format(
                        entities=entities_json,
                        text=combined_text,
                    ),
                    system_instruction=RELATIONSHIP_EXTRACTION_SYSTEM,
                )

            try:
                validated = RelationshipsResponseSchema.model_validate(result or {})
                for rel in validated.relationships:
                    if rel.source_entity.lower() not in entity_names or rel.target_entity.lower() not in entity_names:
                        continue
                    key = f"{rel.source_entity}:{rel.relationship_type}:{rel.target_entity}"
                    if key in seen:
                        continue
                    seen.add(key)
                    try:
                        rel_type = RelationshipType(rel.relationship_type)
                        source_type = EntityType(rel.source_type)
                        target_type = EntityType(rel.target_type)
                    except ValueError:
                        logger.warning("extraction.invalid_relationship_type", rel_type=rel.relationship_type)
                        continue
                    all_relationships.append(
                        ExtractedRelationship(
                            source_entity=rel.source_entity,
                            source_type=source_type,
                            relationship_type=rel_type,
                            target_entity=rel.target_entity,
                            target_type=target_type,
                            source_chunk_ids=batch_chunk_ids,
                            confidence=rel.confidence,
                        )
                    )
            except PydanticValidationError as exc:
                logger.error("extraction.relationship_schema_failed", batch_index=i // self.BATCH_SIZE, error=str(exc))
                raise RuntimeError(f"Relationship validation failed on batch {i // self.BATCH_SIZE}: {exc}")

            if i + self.BATCH_SIZE < len(chunks):
                await asyncio.sleep(1.0)

        logger.info("extraction.relationships_complete", relationship_count=len(all_relationships))
        return all_relationships
