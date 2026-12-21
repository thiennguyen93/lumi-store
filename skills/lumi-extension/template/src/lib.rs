use lumi_extension_api as lumi;

struct Hello;

impl lumi::Guest for Hello {
    fn run_command(name: String, _params: String) -> Result<String, String> {
        match name.as_str() {
            "greet" => {
                let found = lumi::selection()?;
                lumi::alert(&format!("You selected {} characters", found.text.chars().count()))?;
                Ok("greeted".to_string())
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
