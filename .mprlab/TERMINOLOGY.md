# Repository Terminology

This file contains the approved technical nouns and technical verbs for repository documentation.

Use this file with `.mprlab/AGENTS.DOCS.md`. Apply the ASD-STE100 dictionary only within explicitly selected formal STE scope.

Keep this glossary focused on technical terms. For formal STE scope, use the ASD-STE100 dictionary for general words.

Give each term one meaning. Use the same term for the same concept in all documents.

## MPR Lab Technical Nouns

- `FWD`: The deployment framework. Use `fwd` for the installed command.
- `manifest catalog`: A collection of declarations for resources, artifacts or delivery targets.
- `delivery target`: An independently verifiable result at a destination.
- `delivery binding`: The stable name that identifies delivery to a destination across consumers.
- `manifest declaration`: One named entry in a selected manifest catalog.
- `source cutover`: A bounded replacement of an obsolete authoring contract with the current contract.

- `automatic migration`: An ORM operation that brings a database schema in line with the current models.
- `data migration`: A tracked transformation that brings stored rows into the current shape.
- `migration history`: The database record of migration steps that completed successfully.
- `schema migration`: A change to a database structure through the ORM.

- `DNS`: The system that resolves a hostname to its network destination.
- `TLS`: The protocol that protects communication between a client and a server.

- `emulator`: Software that reproduces a device runtime for application tests.
- `physical device`: Hardware used to run an application or do a device test.
- `simulator`: Software that models a device environment for application tests.
- `acceptance criteria`: Conditions that show that a change has the necessary behavior.
- `active issue tracker`: The canonical file that contains current work.
- `ADR`: An architecture decision record.
- `adapter`: A code unit that connects a core module to an external system.
- `agent guide`: A file that gives binding instructions to an agent.
- `API`: A repository-owned application programming interface.
- `API contract`: The canonical schema and behavior of an API.
- `ASD-STE100`: The Simplified Technical English standard for technical documentation.
- `architecture`: The structure, boundaries, and ownership of a software system.
- `App Store Connect`: The Apple service that receives and manages iOS and macOS store artifacts.
- `artifact`: A file or image that a build, release, or generator creates.
- `backlog`: The set of unresolved issues in the active issue tracker.
- `backend client`: A code unit that sends requests to a backend.
- `browser frontend`: A user interface that operates in a web browser.
- `build`: A process or output that converts source code into an artifact.
- `changelog`: A file that records completed changes for releases.
- `characterization test`: A test that records current observable behavior before a refactor.
- `CI`: The repository continuous-integration system.
- `CLI`: A command-line interface.
- `code path`: A sequence of operations in source code.
- `config`: Source-controlled configuration data.
- `container`: An isolated runtime package with an application and its dependencies.
- `contract`: A binding definition of behavior, data, or ownership.
- `credential`: A private value that an external service uses to authenticate an identity.
- `documentation`: Technical information in repository documents.
- `coverage`: Evidence that tests exercise specified behavior.
- `dependency`: An external or internal component that a system requires.
- `dependency injection`: A design that supplies a component's dependencies from outside that component.
- `deployment`: An operation that changes a runtime environment.
- `domain type`: A type that represents validated domain data.
- `EAS`: Expo Application Services for hosted build, submission, and update operations.
- `endpoint`: One HTTP API address and its operation.
- `end-to-end test`: A test of a complete user or caller workflow through the application entry point.
- `end user`: The person who requests or receives the agent work.
- `environment file`: A private file that contains environment variable assignments.
- `environment variable`: A named process input.
- `Expo`: A framework and source config system for React Native mobile clients.
- `Expo CLI`: The Expo command-line tool for local development and native project generation.
- `file permission mode`: A number or symbol that gives filesystem access bits.
- `Google Play`: The Google service that receives and manages Android store artifacts.
- `GitHub Pages`: The GitHub service that hosts a static website from a repository branch.
- `issue`: One tracked unit of work.
- `issue tracker`: A file or system that contains issues.
- `integration test`: A test of a contract between real components through the relevant entry point, with other dependencies controlled when necessary.
- `language checker`: A tool that finds specified language errors.
- `language review`: An agent-owned examination of text against language rules and terminology.
- `manifest`: A source-controlled file that declares resources or configuration.
- `mobile client`: An application for a mobile platform.
- `mobile store artifact`: A signed `.ipa`, `.pkg` or `.aab` file for store publication.
- `native toolchain`: The platform tools that build and sign a mobile store artifact.
- `payload`: Structured data that crosses a system boundary.
- `PDF`: A file that uses the Portable Document Format.
- `PRD`: A product requirement document.
- `private input channel`: A documented process environment, anonymous pipe, or private file input.
- `production code`: Source code that implements repository behavior outside the test suite.
- `producing agent`: The agent that creates or changes technical prose.
- `public entry point`: An interface through which a user or caller uses repository behavior.
- `pull request`: A proposed Git change for review and merge.
- `repository`: A source-controlled project and its files.
- `reference cache`: A private local directory that stores a verified official reference.
- `route`: An API or user-interface address and its handler.
- `runbook`: A technical procedure for an operator or agent.
- `runtime`: An operating instance of a service or application.
- `schema`: A machine-readable definition of structured data.
- `SHA-256`: A cryptographic digest that identifies the verified official reference.
- `source code`: Human-readable instructions that define software behavior.
- `source blocker`: A failure that prevents access to a necessary official source.
- `stack guide`: An agent guide for one language, framework, or runtime.
- `STE reference`: The verified official ASD-STE100 PDF that controls a language review.
- `store publisher`: An FWD adapter that submits a mobile store artifact directly to its store.
- `static website`: A browser frontend that uses generated files without a website server runtime.
- `technical document`: A repository document that contains technical information or instructions.
- `technical noun`: A subject-field noun that the repository approves.
- `technical prose`: English technical text outside code and source-controlled literals.
- `technical verb`: A subject-field verb that the repository approves.
- `test-driven development`: A coding sequence that uses tests of expected behavior to guide implementation.
- `test double`: A substitute for a dependency during a test.
- `test pyramid`: A strategy with many fast unit tests, fewer integration tests, and a small number of end-to-end tests.
- `test shim`: A test-scoped patch or wrapper that redirects a dependency call.
- `unit test`: An in-process test of a unit's observable behavior with controlled dependencies.
- `validation`: Evidence that a change obeys its current contract.
- `worktree`: A Git checkout that has its own working directory.
- `website hostname`: The hostname that identifies a public static website.

- `keychain`: A macOS database that holds credentials and controls private key access.
- `PKCS#12 file`: A file that contains a certificate and its private key.
- `provisioning profile`: An Apple authorization record that connects an application identifier to a certificate and distribution method.
- `signing identity`: A certificate and its corresponding private key for code signing.
- `preparation digest`: A content hash of the recorded inputs for a generated native project.

- `automatic persistence`: Storage of valid user edits without a manual save action.
- `data synchronization`: An update that brings a view into agreement with current stored data.
- `modal`: A dialog that holds input focus until the user closes it.
- `modal editor`: A modal that creates or changes application data.
- `interface style`: The visual and navigation approach of an application or screen: `native` or `artistic`.
- `navigation chrome`: The bars, toolbars, and controls that surround screen content and let the user move between screens.
- `MPR Lab governance block`: The root `AGENTS.md` text between the `<!-- BEGIN MPRLAB-GOVERNANCE -->` and `<!-- END MPRLAB-GOVERNANCE -->` markers. The normalizer replaces this text.
- `migration snapshot`: A fixed collection of effective configuration values for a bounded data migration.

- `prose block`: A complete paragraph, heading, list item, or table cell that the language command examines.
- `section mode`: The procedural or descriptive classification assigned to a document section.

- `correction request`: One prose block, its language findings, and relevant reference context sent to a model.
- `correction round`: One model response and the language checks that examine it.
- `protected literal`: Source text whose exact content the correction command retains.
- `meaning marker`: A number, negative term, condition, or obligation term that the correction command compares.

## Repository Technical Nouns

Add repository-specific technical nouns below this line.

- `map layer`: A named set of geographic features that the map displays.
- `source release`: A dated data publication from a provider such as NOAA or the Census Bureau.
- `map data refresh`: The operation that loads source releases, rebuilds the map layers, and publishes them together.
- `tile archive`: An MBTiles file that holds the vector tiles of one map layer.
- `tile release`: A directory of tile archives with their configuration and source records.
- `station area`: The region nearest to one weather station, clipped to the national outline.
- `geocoder`: The Nominatim service that finds places by name or by coordinates.
- `smoke suite`: The complete integration suite in `tests/smoke`.

- `application onboarding`: Verification that an owned application satisfies governance, local operation, deployment wiring, and validation requirements.
- `structural check`: Inspection of declared files and command definitions without execution of application operations.
- `Makefile`: A repository file that defines Make targets.
- `Make target`: A named command entrypoint or file dependency in a Makefile.

```text
- `term`: Definition with one meaning.
```

- `runtime package`: An installed Gateway executable, its runtime assets, dependency definitions, and package metadata.
- `operator root`: The directory that contains Gateway inventory and private operator inputs.

## MPR Lab Technical Verbs

- `sign`: Apply a cryptographic signature to an artifact with a private key.

- `archive`: Move completed history from the active issue tracker to durable storage.
- `authenticate`: Confirm the identity of a client or user.
- `authorize`: Confirm that an identity can do an operation on a resource.
- `build`: Convert source code into an executable or generated artifact.
- `cache`: Store a verified reference outside a target repository for repeated use.
- `commit`: Record a Git change in repository history.
- `configure`: Set source-controlled values that control system behavior.
- `deploy`: Change a runtime environment to use a specified artifact and configuration.
- `file`: Add an issue to the active issue tracker.
- `generate`: Create an artifact from its canonical source.
- `lint`: Use static rules to find source or document errors.
- `merge`: Add the changes from a pull request to its target branch.
- `normalize`: Change a file to obey one canonical format or contract.
- `parse`: Convert input data into a typed internal value.
- `publish`: Make an artifact available outside the source repository.
- `refactor`: Change code structure without a change to public behavior.
- `regenerate`: Create a generated artifact again from its canonical source.
- `redistribute`: Provide a third-party reference outside its approved distribution method.
- `render`: Convert source data into a visible or machine-readable output.
- `retrieve`: Get an official reference from its approved source.
- `review`: Examine an artifact against its requirements and record the result.
- `scan`: Use an automated process to find specified source patterns.
- `serialize`: Convert a typed value into a transport or storage representation.
- `validate`: Confirm that an input or artifact obeys its contract.
- `verify`: Confirm a result at its public or runtime boundary.

- `persist`: Store application data durably.
- `refresh`: Retrieve current application data for a view.
- `save`: Write edited application data to its durable store.
- `synchronize`: Bring displayed application data into agreement with its current source.

Use the simple present, simple past, simple future, imperative, or infinitive form of these verbs.

## Repository Technical Verbs

Add repository-specific technical verbs below this line.

```text
- `term`: Definition with one meaning and the approved verb forms.
```

## Agent Runtime Terms

- `architect`: A read-only agent that reviews plans, repeated errors, and completed work.
- `controller`: The primary agent that owns task authority and the final result.
- `explorer`: A read-only agent that inspects code and returns evidence.
- `host binding`: The model and effort assigned to a role on one coding host.
- `orchestration`: The rules for role selection, delegation, and review checkpoints.
- `researcher`: A read-only agent that retrieves primary documentation.
- `runtime contract`: The declarative source for shared roles or task steps.
- `runtime renderer`: The module that converts the shared contract into host configuration.
- `governance receipt`: The installation record that identifies the shared source and generated file hashes.
- `worker`: An agent that implements a bounded change and runs validation.

## Orchestration Lifecycle Terms

- `lifecycle policy`: The rules for model adoption, orchestration changes, and module retirement.
- `model qualification`: Agent-owned tests that compare a candidate model with the current role assignment.
- `profile inventory`: The machine-local list of coding hosts and their installation roots.
- `installed revision`: A fixed contract and renderer used for one installation.
- `promotion`: The adoption of a qualified model or orchestration change.
- `retirement`: The removal of an orchestration responsibility and its owned outputs under a recorded policy decision.
- `rollback`: The restoration of a previous installed revision and its owned configuration state.
