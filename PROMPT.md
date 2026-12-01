# Prompts

All prompts are sent to **Gemma-3-1B** (`google/gemma-3-1b-it`). Each document is split into
one chunk per requirement; `{chunk}` below is replaced by that requirement's title and, when
available, the first sentences of its description. The prompts are built by
`build_zero_shot_prompt`, `build_few_shot_prompt` and `build_chain_of_thought_prompt` in
`secreq/extractor.py`.

Shared definition used in every prompt (`{hint}`):

```
A key data element (KDE) is the single entity that a security requirement configures or protects, for example: docker daemon, container, container image, dockerfile, host, audit rule, configuration file, network, swarm, secret, volume, user.
```

## zero-shot

```
You analyze security requirements documents.
{hint}

{chunk}

Which key data element does this requirement apply to? Answer with the element name only (one to three lowercase words), nothing else.
```

## few-shot

```
You analyze security requirements documents.
{hint}

Examples:
Requirement: Ensure that the SSH daemon does not permit root login
Element: ssh daemon

Requirement: Ensure that the Kubernetes API server certificate file permissions are set to 600
Element: configuration file

Requirement: Ensure that pods do not run with the hostNetwork flag set to true
Element: container

Requirement: Ensure that base images are pulled only from an approved registry
Element: container image

Now answer for the next requirement. Reply with the element name only.
{chunk}
Element:
```

## chain-of-thought

```
You analyze security requirements documents.
{hint}

{chunk}

Let's think step by step.
Step 1: In one sentence, say what the requirement asks an administrator to do.
Step 2: In one sentence, say which entity is being configured or protected.
Step 3: On the last line write 'KDE: <element name>' using one to three lowercase words.
```
