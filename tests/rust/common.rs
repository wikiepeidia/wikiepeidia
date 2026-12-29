//! Shared test fixture loader for `tests/rust/` unit and stress suites.

use rank_engine::data::EngineData;

/// Load the repository's real JSON configs into an `EngineData` bundle.
pub fn load_repo_engine_data() -> EngineData {
    let bundle = format!(
        r#"{{"card_themes":{},"streak_copy":{},"pet_stages":{},"pet_countries":{}}}"#,
        include_str!("../../.github/scripts/data/card-themes.json"),
        include_str!("../../.github/scripts/data/streak-copy.json"),
        include_str!("../../.github/scripts/data/pet-stages.json"),
        include_str!("../../.github/scripts/data/pet-countries.json"),
    );
    EngineData::from_bundle_json(&bundle).expect("valid repo EngineData")
}
