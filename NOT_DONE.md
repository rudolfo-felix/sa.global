# Not done

- The semantic embedding index is currently computed at request time and is not yet persisted or incrementally refreshed.
- The evaluator scaffold prints pending rows and does not yet execute/score all agent answers or the additional ten scenarios.
- Full browser and process-restart end-to-end verification remains to be run.
- Azure online access could not be verified because the candidate must add `AZURE_API_KEY` to the local `.env`.
- DSPy optimizer, MLflow, streaming and Docker are omitted.
- The model-driven parser and evidence assessor require live Foundry access. Local fallback parsing only recognizes the challenge's core examples.
