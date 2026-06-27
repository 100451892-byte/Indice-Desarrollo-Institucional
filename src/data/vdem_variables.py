"""Catálogo central de variables V-Dem usadas por la herramienta."""

from typing import Any, Dict, List


def _variable(
    column: str,
    description: str,
    used_by: List[str],
) -> Dict[str, Any]:
    return {
        "column": column,
        "description": description,
        "used_by": used_by,
    }


VDEM_VARIABLES: Dict[str, Dict[str, Any]] = {
    # Pilar: Centralización del poder
    "state_authority_territory": _variable(
        "v2svstterr",
        "Autoridad estatal efectiva sobre el territorio nacional.",
        ["centralizacion_poder"],
    ),

    # Pilar: Pluralismo — arquitectura nacional
    "multiparty_elections_ordinal": _variable(
        "v2elmulpar_ord",
        "Categoría ordinal de elecciones nacionales multipartidistas.",
        ["pluralismo"],
    ),
    "party_formation_barriers": _variable(
        "v2psbars_osp",
        "Barreras prácticas y legales para formar partidos políticos.",
        ["pluralismo"],
    ),
    "party_ban": _variable(
        "v2psparban_osp",
        "Ausencia de prohibiciones oficiales de partidos.",
        ["pluralismo"],
    ),
    "opposition_party_autonomy": _variable(
        "v2psoppaut_osp",
        "Autonomía de los partidos de oposición frente al régimen.",
        ["pluralismo"],
    ),
    "lower_chamber_directly_elected": _variable(
        "v2lgello",
        "Porcentaje de miembros elegidos directamente en la cámara baja o única.",
        ["pluralismo"],
    ),
    "lower_chamber_indirectly_elected": _variable(
        "v2lginello",
        "Porcentaje de miembros elegidos indirectamente en la cámara baja o única.",
        ["pluralismo"],
    ),
    "national_election_free_fair": _variable(
        "v2elfrfair_osp",
        "Elección nacional libre y justa, escala original V-Dem.",
        ["pluralismo"],
    ),
    "lower_chamber_legislates": _variable(
        "v2lglegplo_osp",
        "Necesidad práctica de aprobación de la cámara baja o única para legislar.",
        ["pluralismo"],
    ),
    "lower_chamber_introduces_bills": _variable(
        "v2lgintblo",
        "Capacidad de la cámara baja o única para introducir proyectos de ley.",
        ["pluralismo"],
    ),
    "lower_chamber_committees": _variable(
        "v2lgcomslo_osp",
        "Funcionamiento e influencia de las comisiones de la cámara baja o única.",
        ["pluralismo"],
    ),

    # Pilar: Pluralismo — decisión colectiva del HOS/HOG
    "hos_control_ruling_party": _variable(
        "v2exctlhs_2",
        "El jefe de Estado busca aprobación de la dirección del partido gobernante.",
        ["pluralismo"],
    ),
    "hos_control_royal_council": _variable(
        "v2exctlhs_3",
        "El jefe de Estado busca aprobación de un consejo real.",
        ["pluralismo"],
    ),
    "hos_control_military": _variable(
        "v2exctlhs_4",
        "El jefe de Estado busca aprobación de las fuerzas armadas.",
        ["pluralismo"],
    ),
    "hos_control_religious_body": _variable(
        "v2exctlhs_5",
        "El jefe de Estado busca aprobación de un órgano religioso.",
        ["pluralismo"],
    ),
    "hos_control_tribal_ethnic_council": _variable(
        "v2exctlhs_6",
        "El jefe de Estado busca aprobación de un consejo tribal o étnico.",
        ["pluralismo"],
    ),
    "hog_control_ruling_party": _variable(
        "v2exctlhg_2",
        "El jefe de Gobierno busca aprobación de la dirección del partido gobernante.",
        ["pluralismo"],
    ),
    "hog_control_royal_council": _variable(
        "v2exctlhg_3",
        "El jefe de Gobierno busca aprobación de un consejo real.",
        ["pluralismo"],
    ),
    "hog_control_military": _variable(
        "v2exctlhg_4",
        "El jefe de Gobierno busca aprobación de las fuerzas armadas.",
        ["pluralismo"],
    ),
    "hog_control_religious_body": _variable(
        "v2exctlhg_6",
        "El jefe de Gobierno busca aprobación de un órgano religioso.",
        ["pluralismo"],
    ),
    "hog_control_tribal_ethnic_council": _variable(
        "v2exctlhg_7",
        "El jefe de Gobierno busca aprobación de un consejo tribal o étnico.",
        ["pluralismo"],
    ),

    # Pilar: Pluralismo — representación territorial
    "regional_government_exists": _variable(
        "v2elreggov",
        "Existencia de gobierno regional.",
        ["pluralismo"],
    ),
    "regional_government_elected": _variable(
        "v2elsrgel",
        "Forma de elección de los cargos regionales.",
        ["pluralismo"],
    ),
    "regional_offices_relative_power": _variable(
        "v2elrgpwr_osp",
        "Poder relativo de cargos regionales electos frente a cargos no electos.",
        ["pluralismo"],
    ),
    "local_government_exists": _variable(
        "v2ellocgov",
        "Existencia de gobierno local.",
        ["pluralismo"],
    ),
    "local_government_elected": _variable(
        "v2ellocelc",
        "Forma de elección de los cargos locales.",
        ["pluralismo"],
    ),
    "local_offices_relative_power": _variable(
        "v2ellocpwr_osp",
        "Poder relativo de cargos locales electos frente a cargos no electos.",
        ["pluralismo"],
    ),
    "subnational_election_free_fair": _variable(
        "v2elffelr_osp",
        "Elecciones subnacionales libres y justas, escala original V-Dem.",
        ["pluralismo"],
    ),

    # Pilar: Pluralismo — organizaciones sociales y consulta
    "cso_entry_exit": _variable(
        "v2cseeorgs_osp",
        "Autonomía de organizaciones sociales para entrar y salir de la vida pública.",
        ["pluralismo"],
    ),
    "cso_repression": _variable(
        "v2csreprss_osp",
        "Ausencia de represión estatal contra organizaciones sociales.",
        ["pluralismo"],
    ),
    "cso_consultation": _variable(
        "v2cscnsult_osp",
        "Consulta regular a organizaciones sociales relevantes.",
        ["pluralismo"],
    ),
    "cso_participatory_environment": _variable(
        "v2csprtcpt_osp",
        "Participación popular y diversidad de organizaciones sociales.",
        ["pluralismo"],
    ),

    # Pilar: Pluralismo — inclusividad de la representación
    "legislative_candidate_identity_restrictions": _variable(
        "v2elrstrct",
        "Ausencia de restricciones identitarias para candidaturas legislativas.",
        ["pluralismo"],
    ),
    "hog_identity_restrictions": _variable(
        "v2elrsthog",
        "Ausencia de restricciones identitarias para jefe de Gobierno.",
        ["pluralismo"],
    ),
    "hos_identity_restrictions": _variable(
        "v2elrsthos",
        "Ausencia de restricciones identitarias para jefe de Estado.",
        ["pluralismo"],
    ),
    "power_distributed_social_groups": _variable(
        "v2pepwrsoc_osp",
        "Distribución del poder político entre grupos sociales.",
        ["pluralismo"],
    ),
    "power_distributed_socioeconomic": _variable(
        "v2pepwrses_osp",
        "Distribución del poder político entre grupos socioeconómicos.",
        ["pluralismo"],
    ),
    "power_distributed_gender": _variable(
        "v2pepwrgen_osp",
        "Distribución del poder político por género.",
        ["pluralismo"],
    ),
        # Pilar: Libertad de expresión
    "political_discussion_freedom": _variable(
        "v2xcl_disc",
        "Libertad de la ciudadanía para discutir asuntos políticos.",
        ["libertad_expresion"],
    ),
    "academic_cultural_freedom": _variable(
        "v2clacfree_osp",
        "Libertad académica y cultural sobre asuntos políticamente sensibles.",
        ["libertad_expresion"],
    ),
    "media_government_criticism": _variable(
        "v2mecrit_osp",
        "Capacidad de los medios relevantes para criticar al gobierno.",
        ["libertad_expresion"],
    ),
    "media_political_range": _variable(
        "v2merange_osp",
        "Diversidad de perspectivas políticas en medios relevantes.",
        ["libertad_expresion"],
    ),
    "media_censorship_absence": _variable(
        "v2mecenefm_osp",
        "Ausencia de censura estatal sobre medios tradicionales.",
        ["libertad_expresion"],
    ),
    "internet_censorship_absence": _variable(
        "v2mecenefi_osp",
        "Ausencia de censura política de información en internet.",
        ["libertad_expresion"],
    ),
    "journalist_harassment_absence": _variable(
        "v2meharjrn_osp",
        "Ausencia de acoso, persecución o violencia contra periodistas.",
        ["libertad_expresion"],
    ),
    "media_self_censorship_absence": _variable(
        "v2meslfcen_osp",
        "Ausencia de autocensura periodística en asuntos sensibles.",
        ["libertad_expresion"],
    ),
        # Pilar: Incentivos económicos
    "private_property_rights_men": _variable(
        "v2clprptym_osp",
        "Derecho efectivo de los hombres a adquirir, poseer, heredar y vender propiedad privada.",
        ["incentivos_economicos"],
    ),
    "private_property_rights_women": _variable(
        "v2clprptyw_osp",
        "Derecho efectivo de las mujeres a adquirir, poseer, heredar y vender propiedad privada.",
        ["incentivos_economicos"],
    ),
    "freedom_from_forced_labor_men": _variable(
        "v2clslavem_osp",
        "Libertad de los hombres frente a servidumbre y trabajo forzoso.",
        ["incentivos_economicos"],
    ),
    "freedom_from_forced_labor_women": _variable(
        "v2clslavef_osp",
        "Libertad de las mujeres frente a servidumbre y trabajo forzoso.",
        ["incentivos_economicos"],
    ),
    "freedom_domestic_movement_men": _variable(
        "v2cldmovem_osp",
        "Libertad efectiva de los hombres para desplazarse y establecer residencia dentro del país.",
        ["incentivos_economicos"],
    ),
    "freedom_domestic_movement_women": _variable(
        "v2cldmovew_osp",
        "Libertad efectiva de las mujeres para desplazarse y establecer residencia dentro del país.",
        ["incentivos_economicos"],
    ),
        # Pilar: Competencia de mercados
    "state_business_opportunities_socioeconomic": _variable(
        "v2peasbecon_osp",
        "Igualdad de acceso a oportunidades empresariales del Estado con independencia de la posición socioeconómica.",
        ["competencia_mercados"],
    ),
    "state_business_opportunities_political": _variable(
        "v2peasbepol_osp",
        "Igualdad de acceso a oportunidades empresariales del Estado con independencia de la afiliación o proximidad política.",
        ["competencia_mercados"],
    ),
    "public_sector_corrupt_exchanges": _variable(
        "v2excrptps_osp",
        "Ausencia de favores de empleados públicos a cambio de sobornos, comisiones u otros incentivos materiales.",
        ["competencia_mercados"],
    ),
        # Pilar: Control sobre el poder del líder y de las élites
    "legislature_investigates_executive": _variable(
        "v2lginvstp_osp",
        "Probabilidad de que el legislativo investigue una actuación ilegal, inconstitucional o no ética del ejecutivo y produzca una conclusión desfavorable.",
        ["control_poder_elites"],
    ),
    "legislature_controls_own_resources": _variable(
        "v2lgfunds_osp",
        "Autonomía material del legislativo: control práctico de sus recursos internos sin dependencia del ejecutivo.",
        ["control_poder_elites"],
    ),
    "other_bodies_oversee_executive": _variable(
        "v2lgotovst_osp",
        "Probabilidad de que órganos no legislativos supervisen al ejecutivo y emitan una conclusión desfavorable.",
        ["control_poder_elites"],
    ),
    "executive_bribery_absence": _variable(
        "v2exbribe_osp",
        "Ausencia de intercambios corruptos de favores por sobornos o beneficios materiales dentro del ejecutivo.",
        ["control_poder_elites"],
    ),
    "executive_embezzlement_absence": _variable(
        "v2exembez_osp",
        "Ausencia de apropiación o uso privado de recursos públicos por integrantes del ejecutivo.",
        ["control_poder_elites"],
    ),
    "high_court_independence": _variable(
        "v2juhcind_osp",
        "Independencia del alto tribunal frente al ejecutivo en casos relevantes.",
        ["control_poder_elites"],
    ),
    "lower_court_independence": _variable(
        "v2juncind_osp",
        "Independencia de los tribunales ordinarios e inferiores frente al ejecutivo.",
        ["control_poder_elites"],
    ),
    "high_court_compliance": _variable(
        "v2juhccomp_osp",
        "Cumplimiento del gobierno de las resoluciones importantes del alto tribunal.",
        ["control_poder_elites"],
    ),
    "ordinary_court_compliance": _variable(
        "v2jucomp_osp",
        "Cumplimiento del gobierno de las resoluciones importantes de otros tribunales.",
        ["control_poder_elites"],
    ),
    "executive_respects_constitution": _variable(
        "v2exrescon_osp",
        "Respeto del ejecutivo a la Constitución.",
        ["control_poder_elites"],
    ),
    "impartial_public_administration": _variable(
        "v2clrspct_osp",
        "Aplicación rigurosa e imparcial de la ley por la administración pública, sin arbitrariedad, nepotismo o clientelismo.",
        ["control_poder_elites"],
    ),
    "judicial_decision_integrity": _variable(
        "v2jucorrdc_osp",
        "Ausencia de pagos o sobornos para acelerar, retrasar o alterar decisiones judiciales.",
        ["control_poder_elites"],
    ),
    "legislative_integrity": _variable(
        "v2lgcrrpt_osp",
        "Ausencia de abuso económico del cargo por integrantes del legislativo.",
        ["control_poder_elites"],
    ),
    "campaign_donation_transparency": _variable(
        "v2eldonate_osp",
        "Transparencia y cumplimiento de las obligaciones de declarar donaciones de campaña nacional.",
        ["control_poder_elites"],
    ),
    "programmatic_party_linkages": _variable(
        "v2psprlnks_osp",
        "Vínculos de los partidos con la ciudadanía basados en programas, frente a intercambios clientelares de dinero, regalos o empleo.",
        ["control_poder_elites"],
    ),
    "public_goods_spending": _variable(
        "v2dlencmps_osp",
        "Predominio de gasto público en bienes generales frente a gasto particularista dirigido a grupos, sectores o redes políticas concretas.",
        ["control_poder_elites"],
    ),
}


def get_registered_columns() -> List[str]:
    """Devuelve los códigos originales de V-Dem registrados."""
    columns = [
        info["column"]
        for info in VDEM_VARIABLES.values()
    ]

    return list(dict.fromkeys(columns))


def resolve_vdem_variable(variable: str) -> str:
    """Convierte una clave interna o código V-Dem en el nombre real."""
    variable = variable.strip()

    if variable in VDEM_VARIABLES:
        return VDEM_VARIABLES[variable]["column"]

    if variable in get_registered_columns():
        return variable

    available_keys = ", ".join(VDEM_VARIABLES.keys())

    raise KeyError(
        f"La variable '{variable}' no está registrada. "
        f"Variables disponibles: {available_keys}"
    )


def get_variable_info(variable: str) -> Dict[str, Any]:
    """Devuelve la información completa de una variable registrada."""
    column = resolve_vdem_variable(variable)

    for key, info in VDEM_VARIABLES.items():
        if info["column"] == column:
            return {
                "key": key,
                **info,
            }

    raise KeyError(f"No se encontró información para '{variable}'.")