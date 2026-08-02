"""Neo4j knowledge graph operations."""

from __future__ import annotations

from typing import Any

from rapidfuzz import fuzz

from src.config.logging_config import get_logger
from src.config.neo4j import get_neo4j_driver
from src.types import ExtractedEntity, ExtractedRelationship

logger = get_logger(__name__)

FUZZY_MATCH_THRESHOLD = 85


class GraphService:
    async def upsert_entities(
        self,
        entities: list[ExtractedEntity],
        document_id: str,
        user_id: str,
    ) -> int:
        driver = get_neo4j_driver()
        count = 0
        async with driver.session() as session:
            for entity in entities:
                existing = await self._find_similar_entity(session, entity.name, entity.entity_type.value, user_id)
                if existing:
                    await session.run(
                        """
                        MATCH (e:Entity {id: $id})
                        SET e.document_ids = CASE
                            WHEN $document_id IN e.document_ids THEN e.document_ids
                            ELSE e.document_ids + $document_id
                        END,
                        e.confidence = CASE
                            WHEN $confidence > e.confidence THEN $confidence
                            ELSE e.confidence
                        END,
                        e.updated_at = datetime()
                        """,
                        id=existing["id"],
                        document_id=document_id,
                        confidence=entity.confidence,
                    )
                else:
                    await session.run(
                        """
                        CREATE (e:Entity {
                            id: randomUUID(),
                            name: $name,
                            type: $type,
                            description: $description,
                            document_id: $document_id,
                            document_ids: [$document_id],
                            user_id: $user_id,
                            confidence: $confidence,
                            source_chunk_ids: $source_chunk_ids,
                            created_at: datetime(),
                            updated_at: datetime()
                        })
                        """,
                        name=entity.name,
                        type=entity.entity_type.value,
                        description=entity.description or "",
                        document_id=document_id,
                        user_id=user_id,
                        confidence=entity.confidence,
                        source_chunk_ids=entity.source_chunk_ids,
                    )
                    count += 1
        logger.info("graph.entities_upserted", new_count=count, total=len(entities))
        return count

    async def upsert_relationships(
        self,
        relationships: list[ExtractedRelationship],
        document_id: str,
        user_id: str,
    ) -> int:
        driver = get_neo4j_driver()
        count = 0
        async with driver.session() as session:
            for rel in relationships:
                result = await session.run(
                    """
                    MATCH (source:Entity {name: $source_name, type: $source_type, user_id: $user_id})
                    MATCH (target:Entity {name: $target_name, type: $target_type, user_id: $user_id})
                    MERGE (source)-[r:RELATIONSHIP {type: $rel_type, document_id: $document_id}]->(target)
                    ON CREATE SET
                        r.confidence = $confidence,
                        r.source_chunk_ids = $source_chunk_ids,
                        r.created_at = datetime()
                    ON MATCH SET
                        r.confidence = CASE
                            WHEN $confidence > r.confidence THEN $confidence
                            ELSE r.confidence
                        END,
                        r.updated_at = datetime()
                    RETURN r
                    """,
                    source_name=rel.source_entity,
                    source_type=rel.source_type.value,
                    target_name=rel.target_entity,
                    target_type=rel.target_type.value,
                    rel_type=rel.relationship_type.value,
                    document_id=document_id,
                    user_id=user_id,
                    confidence=rel.confidence,
                    source_chunk_ids=rel.source_chunk_ids,
                )
                record = await result.single()
                if record:
                    count += 1
        logger.info("graph.relationships_upserted", count=count)
        return count

    async def _find_similar_entity(
        self,
        session: Any,
        name: str,
        entity_type: str,
        user_id: str,
    ) -> dict[str, Any] | None:
        result = await session.run(
            """
            MATCH (e:Entity {type: $type, user_id: $user_id})
            RETURN e.id AS id, e.name AS name
            """,
            type=entity_type,
            user_id=user_id,
        )
        records = await result.data()
        for record in records:
            score = fuzz.ratio(name.lower(), record["name"].lower())
            if score >= FUZZY_MATCH_THRESHOLD:
                return record
        return None

    async def search_entities(
        self,
        query: str,
        user_id: str,
        limit: int = 20,
    ) -> list[dict[str, Any]]:
        try:
            driver = get_neo4j_driver()
            async with driver.session() as session:
                result = await session.run(
                    """
                    MATCH (e:Entity {user_id: $user_id})
                    WHERE toLower(e.name) CONTAINS toLower($search_term)
                       OR toLower(e.description) CONTAINS toLower($search_term)
                    RETURN e.id AS id, e.name AS name, e.type AS type,
                           e.description AS description, e.confidence AS confidence
                    LIMIT $limit
                    """,
                    search_term=query,
                    user_id=user_id,
                    limit=limit,
                )
                return await result.data()
        except Exception as exc:
            logger.warning("graph.search_entities_fallback", error=str(exc))
            return []

    async def get_entity_by_id(self, entity_id: str, user_id: str) -> dict[str, Any] | None:
        try:
            driver = get_neo4j_driver()
            async with driver.session() as session:
                result = await session.run(
                    """
                    MATCH (e:Entity {id: $id, user_id: $user_id})
                    RETURN e.id AS id, e.name AS name, e.type AS type,
                           e.description AS description, e.confidence AS confidence,
                           e.document_id AS document_id
                    """,
                    id=entity_id,
                    user_id=user_id,
                )
                record = await result.single()
                return dict(record) if record else None
        except Exception as exc:
            logger.warning("graph.get_entity_by_id_fallback", error=str(exc))
            return None

    async def get_relationships(
        self,
        entity_id: str | None,
        user_id: str,
        limit: int = 50,
    ) -> list[dict[str, Any]]:
        try:
            driver = get_neo4j_driver()
            async with driver.session() as session:
                if entity_id:
                    result = await session.run(
                        """
                        MATCH (source:Entity {user_id: $user_id})-[r:RELATIONSHIP]->(target:Entity {user_id: $user_id})
                        WHERE source.id = $entity_id OR target.id = $entity_id
                        RETURN source.id AS source_id, source.name AS source_name, source.type AS source_type,
                               r.type AS relationship_type, r.confidence AS confidence,
                               target.id AS target_id, target.name AS target_name, target.type AS target_type
                        LIMIT $limit
                        """,
                        entity_id=entity_id,
                        user_id=user_id,
                        limit=limit,
                    )
                else:
                    result = await session.run(
                        """
                        MATCH (source:Entity {user_id: $user_id})-[r:RELATIONSHIP]->(target:Entity {user_id: $user_id})
                        RETURN source.id AS source_id, source.name AS source_name, source.type AS source_type,
                               r.type AS relationship_type, r.confidence AS confidence,
                               target.id AS target_id, target.name AS target_name, target.type AS target_type
                        LIMIT $limit
                        """,
                        user_id=user_id,
                        limit=limit,
                    )
                return await result.data()
        except Exception as exc:
            logger.warning("graph.get_relationships_fallback", error=str(exc))
            return []

    async def graph_search_from_entities(
        self,
        entity_names: list[str],
        user_id: str,
        hops: int = 2,
    ) -> dict[str, Any]:
        try:
            driver = get_neo4j_driver()
            async with driver.session() as session:
                result = await session.run(
                    """
                    MATCH (e:Entity {user_id: $user_id})
                    WHERE toLower(e.name) IN $entity_names
                    OPTIONAL MATCH path = (e)-[r:RELATIONSHIP*1..2]-(connected:Entity {user_id: $user_id})
                    WITH e, collect(DISTINCT connected) AS connected_nodes,
                         collect(DISTINCT r) AS rels
                    RETURN collect(DISTINCT {
                        id: e.id, name: e.name, type: e.type, description: e.description
                    }) AS seed_entities,
                    [n IN connected_nodes | {id: n.id, name: n.name, type: n.type}] AS connected_entities
                    """,
                    entity_names=[n.lower() for n in entity_names],
                    user_id=user_id,
                )
                record = await result.single()
                if not record:
                    return {"entities": [], "relationships": []}

                rel_result = await session.run(
                    """
                    MATCH (source:Entity {user_id: $user_id})-[r:RELATIONSHIP]->(target:Entity {user_id: $user_id})
                    WHERE toLower(source.name) IN $entity_names OR toLower(target.name) IN $entity_names
                    RETURN source.name AS source, r.type AS type, target.name AS target, r.confidence AS confidence
                    LIMIT 50
                    """,
                    entity_names=[n.lower() for n in entity_names],
                    user_id=user_id,
                )
                relationships = await rel_result.data()
                entities = record["seed_entities"] + (record["connected_entities"] or [])

                return {"entities": entities, "relationships": relationships}
        except Exception as exc:
            logger.warning("graph.graph_search_fallback", error=str(exc))
            return {"entities": [], "relationships": []}

    async def delete_by_document(self, document_id: str, user_id: str) -> None:
        try:
            driver = get_neo4j_driver()
            async with driver.session() as session:
                await session.run(
                    """
                    MATCH ()-[r:RELATIONSHIP {document_id: $document_id}]->()
                    DELETE r
                    """,
                    document_id=document_id,
                )
                await session.run(
                    """
                    MATCH (e:Entity {user_id: $user_id})
                    WHERE $document_id IN e.document_ids
                    SET e.document_ids = [d IN e.document_ids WHERE d <> $document_id]
                    WITH e
                    WHERE size(e.document_ids) = 0
                    DETACH DELETE e
                    """,
                    document_id=document_id,
                    user_id=user_id,
                )
            logger.info("graph.delete_by_document", document_id=document_id)
        except Exception as exc:
            logger.warning("graph.delete_by_document_fallback", error=str(exc))

    async def count_entities(self, user_id: str) -> int:
        try:
            driver = get_neo4j_driver()
            async with driver.session() as session:
                result = await session.run(
                    "MATCH (e:Entity {user_id: $user_id}) RETURN count(e) AS count",
                    user_id=user_id,
                )
                record = await result.single()
                return record["count"] if record else 0
        except Exception:
            return 0

    async def count_relationships(self, user_id: str) -> int:
        try:
            driver = get_neo4j_driver()
            async with driver.session() as session:
                result = await session.run(
                    """
                    MATCH (:Entity {user_id: $user_id})-[r:RELATIONSHIP]->(:Entity {user_id: $user_id})
                    RETURN count(r) AS count
                    """,
                    user_id=user_id,
                )
                record = await result.single()
                return record["count"] if record else 0
        except Exception:
            return 0

    async def prune_orphans(self, user_id: str) -> int:
        try:
            driver = get_neo4j_driver()
            async with driver.session() as session:
                result = await session.run(
                    """
                    MATCH (e:Entity {user_id: $user_id})
                    WHERE size(e.document_ids) = 0
                    DETACH DELETE e
                    RETURN count(e) AS pruned
                    """,
                    user_id=user_id,
                )
                record = await result.single()
                return record["pruned"] if record else 0
        except Exception:
            return 0

    async def get_full_graph_data(self, user_id: str, limit: int = 100) -> dict[str, Any]:
        try:
            driver = get_neo4j_driver()
            async with driver.session() as session:
                node_res = await session.run(
                    """
                    MATCH (e:Entity {user_id: $user_id})
                    RETURN e.id AS id, e.name AS label, e.type AS type, e.description AS description
                    LIMIT $limit
                    """,
                    user_id=user_id,
                    limit=limit,
                )
                nodes = await node_res.data()

                edge_res = await session.run(
                    """
                    MATCH (source:Entity {user_id: $user_id})-[r:RELATIONSHIP]->(target:Entity {user_id: $user_id})
                    RETURN elementId(r) AS id, source.id AS source, target.id AS target, r.type AS label
                    LIMIT $limit
                    """,
                    user_id=user_id,
                    limit=limit,
                )
                edges = await edge_res.data()
                return {"nodes": nodes, "edges": edges}
        except Exception as exc:
            logger.warning("graph.get_full_graph_data_fallback", error=str(exc))
            return {"nodes": [], "edges": []}

