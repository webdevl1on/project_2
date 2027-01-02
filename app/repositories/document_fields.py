"""Narrow read projections for one participant. One statement per requested ACL category."""

from sqlalchemy import and_, select

from app.models import (
    Passport,
    Person,
    PersonAddress,
    PersonContact,
    PersonDocument,
    PersonServiceBasis,
    TccOffice,
)


def personal_rows(db, person_id, codes):
    query = select(Person.person_id).where(Person.person_id == person_id)
    if "birth_date" in codes:
        query = query.add_columns(
            Person.birth_day, Person.birth_month, Person.birth_year
        )
    if "personal_number" in codes:
        query = query.add_columns(Person.personal_number)
    kinds = codes & {"actual", "registration"}
    if kinds:
        a = PersonAddress
        query = query.outerjoin(
            a,
            and_(
                a.person_id == Person.person_id,
                a.is_active.is_(True),
                a.kind.in_(kinds),
            ),
        ).add_columns(
            a.id.label("address_id"),
            a.kind,
            a.country,
            a.region,
            a.district,
            a.community,
            a.settlement_type,
            a.settlement,
            a.street_type,
            a.street,
            a.house,
            a.corps,
            a.building,
            a.apartment,
            a.room,
            a.postal_code,
        )
    if "phones" in codes:
        c = PersonContact
        query = (
            query.outerjoin(
                c,
                and_(
                    c.person_id == Person.person_id,
                    c.is_active.is_(True),
                    c.contact_type == "phone",
                ),
            )
            .add_columns(c.id.label("phone_id"), c.value)
            .order_by(c.is_primary.desc(), c.id)
        )
    return db.execute(query).mappings().all()


def document_rows(db, person_id, codes):
    query = select(Person.person_id).where(Person.person_id == person_id)
    if "tax_number" in codes:
        query = query.add_columns(Person.tax_number)
    if codes & {"passport", "issued"}:
        p = Passport
        # Legacy passports may have no document header. Never surface an archived link.
        archived = (
            select(PersonDocument.id)
            .where(
                PersonDocument.passport_id == p.passport_id,
                PersonDocument.is_current.is_(False),
            )
            .exists()
        )
        query = query.outerjoin(
            p, and_(p.person_id == Person.person_id, p.is_active.is_(True), ~archived)
        ).add_columns(p.passport_id)
        if "passport" in codes:
            query = query.add_columns(p.passport_series, p.passport_number)
        if "issued" in codes:
            query = query.add_columns(
                p.passport_issued_by,
                p.passport_issued_day,
                p.passport_issued_month,
                p.passport_issued_year,
            )
    return db.execute(query.limit(2)).mappings().all()


def service_rows(db, person_id, codes):
    basis = PersonServiceBasis
    query = select(basis.id).where(
        basis.person_id == person_id, basis.is_current.is_(True)
    )
    if "mob_date" in codes:
        query = query.add_columns(basis.mobilization_date)
    if "tcc" in codes:
        query = query.outerjoin(
            TccOffice, TccOffice.id == basis.tcc_office_id
        ).add_columns(basis.document_tcc_name, TccOffice.official_name)
    return db.execute(query.limit(2)).mappings().all()
