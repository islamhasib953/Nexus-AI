from app.persistence.database import Database
from app.persistence.memory import MemoryService
from app.routing.context import ContextSelectionService


def test_memory_extraction_and_persistence(tmp_path):
    db_file = tmp_path / "memory_test.db"
    database = Database(f"sqlite:///{db_file}")
    database.create_schema()

    with database.session_factory() as session:
        # Extract Arabic name
        saved = MemoryService.extract_and_save(
            session,
            organization_id="org_test",
            user_id="user_123",
            conversation_id="conv_1",
            text="مرحبا يا ذكاء اصطناعي، انا اسمي اسلام",
        )
        session.commit()
        assert len(saved) >= 1
        assert any(m.key == "name" and m.value == "اسلام" for m in saved)

        # Context generation should now include this memory
        context_service = ContextSelectionService()
        selected = context_service.select(
            session,
            conversation_id="conv_2",  # Different conversation!
            prompt="ماهو اسمي؟",
            include_history=False,
            user_id="user_123",
            organization_id="org_test",
        )
        assert "User profile & persistent memories:" in selected.prompt
        assert "name: اسلام" in selected.prompt
        assert "ماهو اسمي؟" in selected.prompt


def test_memory_update_existing_key(tmp_path):
    db_file = tmp_path / "memory_update.db"
    database = Database(f"sqlite:///{db_file}")
    database.create_schema()

    with database.session_factory() as session:
        MemoryService.save_memory(
            session,
            organization_id="org_test",
            user_id="user_abc",
            key="name",
            value="OldName",
        )
        session.commit()

        # Update
        updated = MemoryService.save_memory(
            session,
            organization_id="org_test",
            user_id="user_abc",
            key="name",
            value="NewName",
        )
        session.commit()
        assert updated.value == "NewName"

        memories = MemoryService.get_user_memories(session, "org_test", "user_abc")
        assert len(memories) == 1
        assert memories[0].value == "NewName"


def test_memory_extract_role_and_preference(tmp_path):
    db_file = tmp_path / "memory_role.db"
    database = Database(f"sqlite:///{db_file}")
    database.create_schema()

    with database.session_factory() as session:
        saved = MemoryService.extract_and_save(
            session,
            organization_id="org_test",
            user_id="user_role",
            conversation_id="conv_role",
            text="أنا أعمل كـ مهندس وأحب البرمجة وتطوير الأنظمة",
        )
        session.commit()
        keys = {m.key for m in saved}
        assert "role" in keys or "preference" in keys
