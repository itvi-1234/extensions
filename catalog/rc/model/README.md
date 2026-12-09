# Model extension

Use this extension when your workload sends requests to an AI model, such as a
large language model or an embedding model.

Your code is written for one API shape: the way it sends a request and reads
the answer. That shape is the interface type. Code written for the OpenAI Chat
Completions API cannot talk to a model that only accepts the Anthropic Messages
API, even if both models are good enough. Many providers and model servers
offer the same shape (vLLM and Ollama both serve OpenAI Chat Completions, for
example), so the interface type says how your code talks to the model, not who
makes the model.

The first release is [`0.1.0`](releases/0.1.0/runtimeconditions.extension.yaml).

## Interface types

| Interface type | API shape | Fields |
| --- | --- | --- |
| `openai_chat_completions` | OpenAI Chat Completions, `POST /v1/chat/completions` | `capabilities`, `minContextTokens` |
| `openai_responses` | OpenAI Responses, `POST /v1/responses` | `capabilities`, `minContextTokens` |
| `anthropic_messages` | Anthropic Messages, `POST /v1/messages` | `capabilities`, `minContextTokens` |
| `gemini_generate_content` | Gemini API `generateContent` and `streamGenerateContent` (Vertex AI accepts the same request shape) | `capabilities`, `minContextTokens` |
| `gemini_interactions` | Gemini Interactions API, `POST /v1beta/interactions` | `capabilities`, `minContextTokens` |
| `bedrock_converse` | Amazon Bedrock `Converse` and `ConverseStream` | `capabilities`, `minContextTokens` |
| `openai_embeddings` | OpenAI Embeddings, `POST /v1/embeddings` | `dimensions` |

Each interface type has its own schema, so a field can only be used where it
makes sense. For example, `dimensions` is accepted only on `openai_embeddings`.

## Example: a support assistant

A support assistant chats with users through the Anthropic Messages API. The
model must be able to call tools and stream its answer, and the assistant needs
a context window of at least 200,000 tokens. It also searches old tickets, so it
turns text into vectors with the OpenAI Embeddings API. Its vector database
stores vectors with 1536 numbers. It uses two models, so it declares two
Conditions, each with a name:

```yaml
- name: chat-model
  kind: rc.model
  interface:
    type: anthropic_messages
    capabilities: [tool_use, streaming]
    minContextTokens: 200000
- name: embedding-model
  kind: rc.model
  interface:
    type: openai_embeddings
    dimensions: 1536
```

The [resulting profile](examples/support-assistant-profile.yaml) declares the
extension and includes the same Conditions.

```yaml
apiVersion: runtimeconditions.io/v1alpha1
kind: RuntimeConditionsProfile
metadata:
  name: support-assistant
workload:
  uri: https://example.com/support-assistant
extensions:
  - https://runtimeconditions.io/extensions/rc/model/0.1.0/runtimeconditions.extension.yaml:0.1.0
conditions:
  - name: chat-model
    kind: rc.model
    interface:
      type: anthropic_messages
      capabilities: [tool_use, streaming]
      minContextTokens: 200000
  - name: embedding-model
    kind: rc.model
    interface:
      type: openai_embeddings
      dimensions: 1536
```

## Example: an invoice reader

An invoice reader sends photos of invoices to a model through the Gemini API
`generateContent` method, and gets back JSON that matches its schema:

```yaml
- name: invoice-model
  kind: rc.model
  interface:
    type: gemini_generate_content
    capabilities: [vision, structured_output]
```

The [resulting profile](examples/invoice-reader-profile.yaml):

```yaml
apiVersion: runtimeconditions.io/v1alpha1
kind: RuntimeConditionsProfile
metadata:
  name: invoice-reader
workload:
  uri: https://example.com/invoice-reader
extensions:
  - https://runtimeconditions.io/extensions/rc/model/0.1.0/runtimeconditions.extension.yaml:0.1.0
conditions:
  - name: invoice-model
    kind: rc.model
    interface:
      type: gemini_generate_content
      capabilities: [vision, structured_output]
```

## Capabilities

`capabilities` lists what the model must be able to do. It is optional, and
each value may appear only once. The list is open: any value in lower case
words joined by `_` is accepted, so a workload can ask for something new
before this extension knows about it. The platform must understand a value to
fulfill it, and tells you when it does not. These values are known:

| Value | The model can |
| --- | --- |
| `vision` | take pictures as input and understand them |
| `tool_use` | ask the workload to call tools (functions) that it defines, and use the results |
| `structured_output` | answer with JSON that matches a JSON Schema that the workload gives |
| `streaming` | send its answer in parts while it writes it |
| `reasoning` | think before it answers, with a setting for how much it thinks |
| `pdf_input` | take PDF files as input |
| `audio_input` | take sound, such as speech, as input |

`audio_input` is not listed for `openai_responses` and `anthropic_messages`,
because those APIs do not take audio input today.

`capabilities` is not part of `openai_embeddings`: an embedding model only
turns input into vectors.

## Context window

`minContextTokens` is the smallest context window that the model must have, in
tokens. The workload does not pick the model. It states a lower bound, and the
platform picks a model that meets it, or tells you that it cannot. This works
like `minMemoryMiB` in the [GPU extension](../gpu/): the workload knows how
much it needs (for example, because it sends whole documents in one request),
and the platform knows which models it can offer.

`openai_embeddings` has no `minContextTokens`. An embedding model has a limit
on the size of each input, but the workload controls that itself when it splits
text into pieces before it sends them.

## Dimensions

`dimensions` is how many numbers each embedding vector must have. Set it when
your workload keeps the vectors in a vector database with a fixed size: the two
must match, or the database rejects the vectors. With the OpenAI Embeddings
API, the platform can ask a model that supports it for shorter vectors, or pick
a model whose vectors already have this size. Leave it out to use the model's
own size. A vector database extension is planned, and its size should match
this field.

## What this extension does not say

It does not name a model, a provider, an address, API keys or other
credentials, rate limits, prices or regions. The platform decides those. It
also does not say how the workload gets the address and key of the model; for
now, the platform passes them in a way it chooses.
