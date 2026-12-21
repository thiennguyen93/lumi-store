use lumi_extension_api as lumi;

struct Hello;

/// One param of a command, by name. Params arrive as a JSON object whose
/// values are all strings, whatever the field's kind; a field left alone
/// arrives at its manifest default, one with no default may be absent.
fn param(params: &str, name: &str) -> Option<String> {
    let object: serde_json::Value = serde_json::from_str(params).ok()?;
    object.get(name)?.as_str().map(str::to_string)
}

impl lumi::Guest for Hello {
    fn run_command(name: String, params: String) -> Result<String, String> {
        match name.as_str() {
            // The answer is what an agent's lumi_extension_run reads; a person
            // pressing a shortcut sees nothing of it — call lumi::alert for that.
            "greet" => {
                let who = param(&params, "name").filter(|n| !n.trim().is_empty()).unwrap_or_else(|| "world".to_string());
                Ok(format!("Hello, {who}!"))
            }
            other => Err(format!("no {other} command")),
        }
    }

    fn run_node(name: String, _params: String, _items: String) -> Result<String, String> {
        Err(format!("no {name} node"))
    }

    fn run_ui(window: String, _request: String) -> Result<String, String> {
        Err(format!("no {window} window"))
    }

    fn on_lifecycle(_event: lumi::Lifecycle) -> Result<(), String> {
        Ok(())
    }

    fn on_event(_name: String, _payload: String) -> Result<(), String> {
        Ok(())
    }
}

lumi::register!(Hello);
