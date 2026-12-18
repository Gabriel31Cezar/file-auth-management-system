import hashlib
import mimetypes
import shutil
import uuid
from pathlib import Path

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile, status
from fastapi.responses import FileResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from database import get_db
from dependencies import get_current_user
from models import FileRecord, User
from organizer import organize_file
from schemas import FileOut, FileRename

router = APIRouter(prefix="/files", tags=["Arquivos"])

STORAGE_DIR = Path(__file__).parent / "storage"
INBOX_DIR = STORAGE_DIR / "inbox"
ORGANIZED_DIR = STORAGE_DIR / "organized"
MAX_SIZE = 50 * 1024 * 1024  # 50 MB


def _obter_registro_e_caminho(file_id: int, user: User, db: Session) -> tuple[FileRecord, Path]:
    registro: FileRecord | None = db.execute(
        select(FileRecord).where(
            FileRecord.id == file_id,
            FileRecord.owner_id == user.id,
        )
    ).scalar_one_or_none()
    if registro is None:
        raise HTTPException(status_code=404, detail="Arquivo não encontrado.")

    base_usuario = (ORGANIZED_DIR / user.username).resolve()
    caminho = (base_usuario / registro.stored_path).resolve()
    if not caminho.is_relative_to(base_usuario) or not caminho.exists():
        raise HTTPException(status_code=404, detail="Arquivo físico não encontrado.")
    return registro, caminho


@router.post("/upload", response_model=FileOut, status_code=status.HTTP_201_CREATED)
def upload_file(
    arquivo: UploadFile = File(...),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    nome = Path((arquivo.filename or "").replace("\\", "/")).name
    if nome in ("", ".", ".."):
        raise HTTPException(status_code=400, detail="Arquivo sem nome válido.")

    pasta_temp = INBOX_DIR / uuid.uuid4().hex
    pasta_temp.mkdir(parents=True)
    temporario = pasta_temp / nome
    tamanho = 0
    hasher = hashlib.sha256()

    try:
        with temporario.open("wb") as saida:
            while bloco := arquivo.file.read(1024 * 1024):
                tamanho += len(bloco)
                if tamanho > MAX_SIZE:
                    raise HTTPException(
                        status_code=413, detail="Arquivo maior que 50 MB."
                    )
                hasher.update(bloco)
                saida.write(bloco)

        file_hash = hasher.hexdigest()
        duplicado = (
            db.scalar(
                select(FileRecord.id).where(
                    FileRecord.owner_id == user.id,
                    FileRecord.file_hash == file_hash,
                )
            )
            is not None
        )
        resultado = organize_file(temporario, ORGANIZED_DIR / user.username)
    finally:
        shutil.rmtree(pasta_temp, ignore_errors=True)

    registro = FileRecord()
    registro.owner_id = user.id
    registro.original_name = nome
    registro.category = resultado["categoria"]
    registro.stored_path = resultado["destino"]
    registro.size = tamanho
    registro.file_hash = file_hash
    registro.status = "Duplicado" if duplicado else "Organizado"

    db.add(registro)
    db.commit()
    db.refresh(registro)
    return registro


@router.get("", response_model=list[FileOut])
def listar_historico(
    busca: str | None = None,
    categoria: str | None = None,
    limite: int = Query(100, ge=1, le=500),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    consulta = select(FileRecord).where(FileRecord.owner_id == user.id)
    if busca:
        consulta = consulta.where(FileRecord.original_name.ilike(f"%{busca}%"))
    if categoria:
        consulta = consulta.where(FileRecord.category == categoria)
    consulta = consulta.order_by(FileRecord.created_at.desc()).limit(limite)
    return list(db.scalars(consulta))


@router.get("/{file_id}/download")
def baixar_arquivo(
    file_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    registro, caminho = _obter_registro_e_caminho(file_id, user, db)
    return FileResponse(path=caminho, filename=registro.original_name)


@router.get("/{file_id}/preview")
def visualizar_arquivo(
    file_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    registro, caminho = _obter_registro_e_caminho(file_id, user, db)
    tipo, _ = mimetypes.guess_type(registro.original_name)
    return FileResponse(
        path=caminho,
        media_type=tipo or "application/octet-stream",
        headers={"Content-Disposition": "inline"},
    )


@router.patch("/{file_id}", response_model=FileOut)
def renomear_arquivo(
    file_id: int,
    dados: FileRename,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    registro, _ = _obter_registro_e_caminho(file_id, user, db)
    novo_nome = Path(dados.original_name.replace("\\", "/")).name.strip()
    if novo_nome in ("", ".", ".."):
        raise HTTPException(status_code=400, detail="Nome de arquivo inválido.")
    registro.original_name = novo_nome
    db.commit()
    db.refresh(registro)
    return registro


@router.delete("/{file_id}", status_code=status.HTTP_204_NO_CONTENT)
def excluir_arquivo(
    file_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    registro, caminho = _obter_registro_e_caminho(file_id, user, db)
    caminho.unlink(missing_ok=True)
    db.delete(registro)
    db.commit()